#include "maxxen/process.hpp"

#include <algorithm>
#include <chrono>
#include <vector>

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#else
#include <cerrno>
#include <csignal>
#include <cstring>
#include <fcntl.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <unistd.h>
#endif

namespace maxxen {

#ifdef _WIN32

namespace {

std::wstring utf8ToWide(const std::string& s) {
    if (s.empty()) return {};
    int n = MultiByteToWideChar(CP_UTF8, 0, s.data(), static_cast<int>(s.size()), nullptr, 0);
    if (n <= 0) return {};
    std::wstring out(static_cast<size_t>(n), L'\0');
    MultiByteToWideChar(CP_UTF8, 0, s.data(), static_cast<int>(s.size()), out.data(), n);
    return out;
}

std::wstring buildCommandLine(const std::string& exePath, const std::vector<std::string>& args) {
    auto quote = [](const std::wstring& s) -> std::wstring {
        std::wstring out = L"\"";
        for (wchar_t c : s) {
            if (c == L'"') out += L"\\\"";
            else out += c;
        }
        out += L"\"";
        return out;
    };
    std::wstring cmd = quote(utf8ToWide(exePath));
    for (const auto& a : args) {
        cmd += L" ";
        cmd += quote(utf8ToWide(a));
    }
    return cmd;
}

}  // namespace

Process::~Process() {
    shutdown(300);
}

bool Process::start(const std::string& exePath,
                    const std::vector<std::string>& args,
                    const std::string& workDir,
                    std::string& err) {
    if (started_) {
        shutdown(200);
    }

    SECURITY_ATTRIBUTES sa{};
    sa.nLength = sizeof(SECURITY_ATTRIBUTES);
    sa.bInheritHandle = TRUE;

    HANDLE stdinRead = nullptr, stdinWrite = nullptr;
    HANDLE stdoutRead = nullptr, stdoutWrite = nullptr;
    HANDLE stderrRead = nullptr, stderrWrite = nullptr;

    if (!CreatePipe(&stdinRead, &stdinWrite, &sa, 0)) {
        err = "CreatePipe(stdin) failed";
        return false;
    }
    if (!SetHandleInformation(stdinWrite, HANDLE_FLAG_INHERIT, 0)) {
        err = "SetHandleInformation(stdin) failed";
        CloseHandle(stdinRead); CloseHandle(stdinWrite);
        return false;
    }
    if (!CreatePipe(&stdoutRead, &stdoutWrite, &sa, 0)) {
        err = "CreatePipe(stdout) failed";
        CloseHandle(stdinRead); CloseHandle(stdinWrite);
        return false;
    }
    if (!SetHandleInformation(stdoutRead, HANDLE_FLAG_INHERIT, 0)) {
        err = "SetHandleInformation(stdout) failed";
        CloseHandle(stdinRead); CloseHandle(stdinWrite); CloseHandle(stdoutRead); CloseHandle(stdoutWrite);
        return false;
    }
    if (!CreatePipe(&stderrRead, &stderrWrite, &sa, 0)) {
        err = "CreatePipe(stderr) failed";
        CloseHandle(stdinRead); CloseHandle(stdinWrite); CloseHandle(stdoutRead); CloseHandle(stdoutWrite);
        return false;
    }
    if (!SetHandleInformation(stderrRead, HANDLE_FLAG_INHERIT, 0)) {
        err = "SetHandleInformation(stderr) failed";
        CloseHandle(stdinRead); CloseHandle(stdinWrite); CloseHandle(stdoutRead); CloseHandle(stdoutWrite);
        CloseHandle(stderrRead); CloseHandle(stderrWrite);
        return false;
    }

    STARTUPINFOW si{};
    si.cb = sizeof(STARTUPINFOW);
    si.dwFlags = STARTF_USESTDHANDLES;
    si.hStdInput = stdinRead;
    si.hStdOutput = stdoutWrite;
    si.hStdError = stderrWrite;

    PROCESS_INFORMATION pi{};
    std::wstring cmd = buildCommandLine(exePath, args);
    std::wstring wdir = utf8ToWide(workDir);
    LPCWSTR cwd = wdir.empty() ? nullptr : wdir.c_str();

    BOOL ok = CreateProcessW(nullptr, cmd.data(), nullptr, nullptr, TRUE, CREATE_NO_WINDOW,
                             nullptr, cwd, &si, &pi);
    DWORD lastErr = GetLastError();

    CloseHandle(stdinRead);
    CloseHandle(stdoutWrite);
    CloseHandle(stderrWrite);

    if (!ok) {
        err = "CreateProcessW failed for " + exePath + " (err=" + std::to_string(lastErr) + ")";
        CloseHandle(stdinWrite); CloseHandle(stdoutRead); CloseHandle(stderrRead);
        return false;
    }

    hProcess_ = pi.hProcess;
    hThread_ = pi.hThread;
    hStdinWrite_ = stdinWrite;
    hStdoutRead_ = stdoutRead;
    hStderrRead_ = stderrRead;
    pid_ = pi.dwProcessId;
    started_ = true;
    eof_.store(false);
    stdoutRemainder_.clear();
    {
        std::lock_guard<std::mutex> lk(queueMutex_);
        lines_.clear();
        stdoutRemainder_.clear();
    }
    {
        std::lock_guard<std::mutex> lk(stderrMutex_);
        stderrTail_.clear();
    }

    stdoutThread_ = std::thread(&Process::stdoutLoop, this);
    stderrThread_ = std::thread(&Process::stderrLoop, this);
    return true;
}

bool Process::sendLine(const std::string& line) {
    if (!hStdinWrite_) return false;
    std::lock_guard<std::mutex> lk(writeMutex_);
    std::string data = line;
    data.push_back('\n');
    DWORD totalWritten = 0;
    while (totalWritten < data.size()) {
        DWORD written = 0;
        BOOL ok = WriteFile(static_cast<HANDLE>(hStdinWrite_),
                            data.data() + totalWritten,
                            static_cast<DWORD>(data.size() - totalWritten),
                            &written, nullptr);
        if (!ok || written == 0) {
            return false;
        }
        totalWritten += written;
    }
    return true;
}

LineResult Process::waitLine(std::string& out, int timeoutMs) {
    std::unique_lock<std::mutex> lk(queueMutex_);
    auto pred = [this] { return !lines_.empty() || eof_.load(); };
    if (timeoutMs < 0) {
        queueCv_.wait(lk, pred);
    } else {
        if (!queueCv_.wait_for(lk, std::chrono::milliseconds(timeoutMs), pred)) {
            return LineResult::Timeout;
        }
    }
    if (!lines_.empty()) {
        out = std::move(lines_.front());
        lines_.pop_front();
        return LineResult::Line;
    }
    return LineResult::Eof;
}

bool Process::isRunning() const {
    if (!hProcess_) return false;
    return WaitForSingleObject(static_cast<HANDLE>(hProcess_), 0) == WAIT_TIMEOUT;
}

std::string Process::stderrTail() const {
    std::lock_guard<std::mutex> lk(stderrMutex_);
    return stderrTail_;
}

void Process::stdoutLoop() {
    char buf[4096];
    HANDLE h = static_cast<HANDLE>(hStdoutRead_);
    while (true) {
        DWORD n = 0;
        BOOL ok = ReadFile(h, buf, sizeof(buf), &n, nullptr);
        if (!ok || n == 0) break;
        {
            std::lock_guard<std::mutex> lk(queueMutex_);
            stdoutRemainder_.append(buf, n);
            size_t pos;
            while ((pos = stdoutRemainder_.find('\n')) != std::string::npos) {
                std::string line = stdoutRemainder_.substr(0, pos);
                if (!line.empty() && line.back() == '\r') line.pop_back();
                lines_.push_back(std::move(line));
                stdoutRemainder_.erase(0, pos + 1);
            }
        }
        queueCv_.notify_all();
    }
    {
        std::lock_guard<std::mutex> lk(queueMutex_);
        if (!stdoutRemainder_.empty()) {
            if (stdoutRemainder_.back() == '\r') stdoutRemainder_.pop_back();
            lines_.push_back(std::move(stdoutRemainder_));
            stdoutRemainder_.clear();
        }
        eof_.store(true);
    }
    queueCv_.notify_all();
}

void Process::stderrLoop() {
    char buf[4096];
    HANDLE h = static_cast<HANDLE>(hStderrRead_);
    while (true) {
        DWORD n = 0;
        BOOL ok = ReadFile(h, buf, sizeof(buf), &n, nullptr);
        if (!ok || n == 0) break;
        std::lock_guard<std::mutex> lk(stderrMutex_);
        stderrTail_.append(buf, n);
        constexpr size_t kMaxTail = 4096;
        if (stderrTail_.size() > kMaxTail) {
            stderrTail_.erase(0, stderrTail_.size() - kMaxTail);
        }
    }
}

void Process::shutdown(int graceMs) {
    if (!started_) return;

    if (hProcess_ && isRunning() && graceMs > 0) {
        WaitForSingleObject(static_cast<HANDLE>(hProcess_), static_cast<DWORD>(graceMs));
    }

    {
        std::lock_guard<std::mutex> lk(writeMutex_);
        if (hStdinWrite_) {
            CloseHandle(static_cast<HANDLE>(hStdinWrite_));
            hStdinWrite_ = nullptr;
        }
    }

    if (hProcess_) {
        if (isRunning()) {
            TerminateProcess(static_cast<HANDLE>(hProcess_), 1);
            WaitForSingleObject(static_cast<HANDLE>(hProcess_), 1000);
        }
        CloseHandle(static_cast<HANDLE>(hProcess_));
        hProcess_ = nullptr;
    }
    if (hThread_) {
        CloseHandle(static_cast<HANDLE>(hThread_));
        hThread_ = nullptr;
    }

    if (stdoutThread_.joinable()) stdoutThread_.join();
    if (stderrThread_.joinable()) stderrThread_.join();

    if (hStdoutRead_) {
        CloseHandle(static_cast<HANDLE>(hStdoutRead_));
        hStdoutRead_ = nullptr;
    }
    if (hStderrRead_) {
        CloseHandle(static_cast<HANDLE>(hStderrRead_));
        hStderrRead_ = nullptr;
    }
    started_ = false;
    pid_ = 0;
    eof_.store(true);
}

#else  // POSIX (Linux/macOS)

namespace {

void setCloExec(int fd) {
    int flags = fcntl(fd, F_GETFD, 0);
    if (flags >= 0) fcntl(fd, F_SETFD, flags | FD_CLOEXEC);
}

void closeFd(int& fd) {
    if (fd >= 0) {
        ::close(fd);
        fd = -1;
    }
}

}  // namespace

Process::~Process() {
    shutdown(300);
}

bool Process::start(const std::string& exePath,
                    const std::vector<std::string>& args,
                    const std::string& workDir,
                    std::string& err) {
    if (started_) {
        shutdown(200);
    }

    // Writing to a child that exited must return EPIPE rather than killing this process.
    std::signal(SIGPIPE, SIG_IGN);

    // Prepare argv before fork() so the child uses only async-signal-safe calls.
    std::vector<char*> argv;
    argv.reserve(args.size() + 2);
    argv.push_back(const_cast<char*>(exePath.c_str()));
    for (const auto& a : args) argv.push_back(const_cast<char*>(a.c_str()));
    argv.push_back(nullptr);

    int inPipe[2] = {-1, -1};
    int outPipe[2] = {-1, -1};
    int errPipe[2] = {-1, -1};
    int execPipe[2] = {-1, -1};
    if (::pipe(inPipe) != 0 || ::pipe(outPipe) != 0 ||
        ::pipe(errPipe) != 0 || ::pipe(execPipe) != 0) {
        err = "pipe() failed: " + std::string(std::strerror(errno));
        if (inPipe[0] >= 0) { ::close(inPipe[0]); ::close(inPipe[1]); }
        if (outPipe[0] >= 0) { ::close(outPipe[0]); ::close(outPipe[1]); }
        if (errPipe[0] >= 0) { ::close(errPipe[0]); ::close(errPipe[1]); }
        if (execPipe[0] >= 0) { ::close(execPipe[0]); ::close(execPipe[1]); }
        return false;
    }
    setCloExec(inPipe[1]);
    setCloExec(outPipe[0]);
    setCloExec(errPipe[0]);
    setCloExec(execPipe[1]);

    pid_t pid = ::fork();
    if (pid < 0) {
        err = "fork() failed: " + std::string(std::strerror(errno));
        ::close(inPipe[0]); ::close(inPipe[1]);
        ::close(outPipe[0]); ::close(outPipe[1]);
        ::close(errPipe[0]); ::close(errPipe[1]);
        ::close(execPipe[0]); ::close(execPipe[1]);
        return false;
    }
    if (pid == 0) {
        ::close(execPipe[0]);
        auto keepStd = [](int fd, int target) -> bool {
            if (fd == target) {
                int flags = fcntl(fd, F_GETFD, 0);
                if (flags >= 0) fcntl(fd, F_SETFD, flags & ~FD_CLOEXEC);
                return true;
            }
            return ::dup2(fd, target) >= 0;
        };
        if (!keepStd(inPipe[0], STDIN_FILENO) ||
            !keepStd(outPipe[1], STDOUT_FILENO) ||
            !keepStd(errPipe[1], STDERR_FILENO)) {
            int childErr = errno ? errno : EIO;
            ssize_t ignored = ::write(execPipe[1], &childErr, sizeof(childErr));
            (void)ignored;
            ::_exit(127);
        }
        auto closeOther = [](int fd) {
            if (fd > 2) ::close(fd);
        };
        closeOther(inPipe[0]);
        closeOther(inPipe[1]);
        closeOther(outPipe[0]);
        closeOther(outPipe[1]);
        closeOther(errPipe[0]);
        closeOther(errPipe[1]);
        if (!workDir.empty()) {
            if (::chdir(workDir.c_str()) != 0) {
                // Best effort: continue from current working directory.
            }
        }
        ::execvp(exePath.c_str(), argv.data());
        int childErr = errno ? errno : ENOEXEC;
        ssize_t ignored = ::write(execPipe[1], &childErr, sizeof(childErr));
        (void)ignored;
        ::_exit(127);
    }

    ::close(execPipe[1]);
    ::close(inPipe[0]);
    ::close(outPipe[1]);
    ::close(errPipe[1]);

    // execPipe[1] is FD_CLOEXEC: EOF means exec succeeded; data means exec failed.
    int childErrno = 0;
    size_t got = 0;
    while (got < sizeof(childErrno)) {
        ssize_t en = ::read(execPipe[0],
                            reinterpret_cast<char*>(&childErrno) + got,
                            sizeof(childErrno) - got);
        if (en < 0) {
            if (errno == EINTR) continue;
            if (got == 0) childErrno = errno;
            break;
        }
        if (en == 0) break;
        got += static_cast<size_t>(en);
    }
    ::close(execPipe[0]);
    if (got != 0) {
        err = "exec failed for " + exePath + ": " + std::string(std::strerror(childErrno));
        ::close(inPipe[1]);
        ::close(outPipe[0]);
        ::close(errPipe[0]);
        int status = 0;
        while (::waitpid(pid, &status, 0) < 0 && errno == EINTR) {}
        return false;
    }

    stdinFd_ = inPipe[1];
    stdoutFd_ = outPipe[0];
    stderrFd_ = errPipe[0];
    pid_ = static_cast<uint32_t>(pid);
    started_ = true;
    eof_.store(false);
    exited_.store(false);
    {
        std::lock_guard<std::mutex> lk(queueMutex_);
        lines_.clear();
        stdoutRemainder_.clear();
    }
    {
        std::lock_guard<std::mutex> lk(stderrMutex_);
        stderrTail_.clear();
    }
    stdoutThread_ = std::thread(&Process::stdoutLoop, this);
    stderrThread_ = std::thread(&Process::stderrLoop, this);
    return true;
}

bool Process::sendLine(const std::string& line) {
    std::lock_guard<std::mutex> lk(writeMutex_);
    if (stdinFd_ < 0) return false;
    std::string data = line;
    data.push_back('\n');
    size_t off = 0;
    while (off < data.size()) {
        ssize_t n = ::write(stdinFd_, data.data() + off, data.size() - off);
        if (n < 0) {
            if (errno == EINTR) continue;
            return false;
        }
        if (n == 0) return false;
        off += static_cast<size_t>(n);
    }
    return true;
}

LineResult Process::waitLine(std::string& out, int timeoutMs) {
    std::unique_lock<std::mutex> lk(queueMutex_);
    auto pred = [this] { return !lines_.empty() || eof_.load(); };
    if (timeoutMs < 0) {
        queueCv_.wait(lk, pred);
    } else {
        if (!queueCv_.wait_for(lk, std::chrono::milliseconds(timeoutMs), pred)) {
            return LineResult::Timeout;
        }
    }
    if (!lines_.empty()) {
        out = std::move(lines_.front());
        lines_.pop_front();
        return LineResult::Line;
    }
    return LineResult::Eof;
}

bool Process::isRunning() const {
    if (!started_ || pid_ == 0) return false;
    if (exited_.load()) return false;
    int status = 0;
    pid_t r = ::waitpid(static_cast<pid_t>(pid_), &status, WNOHANG);
    if (r == static_cast<pid_t>(pid_)) {
        exited_.store(true);
        return false;
    }
    if (r < 0 && errno == ECHILD) {
        exited_.store(true);
        return false;
    }
    return true;
}

std::string Process::stderrTail() const {
    std::lock_guard<std::mutex> lk(stderrMutex_);
    return stderrTail_;
}

void Process::stdoutLoop() {
    char buf[4096];
    int fd = stdoutFd_;
    while (fd >= 0) {
        ssize_t n = ::read(fd, buf, sizeof(buf));
        if (n < 0) {
            if (errno == EINTR) continue;
            break;
        }
        if (n == 0) break;
        {
            std::lock_guard<std::mutex> lk(queueMutex_);
            stdoutRemainder_.append(buf, static_cast<size_t>(n));
            size_t pos;
            while ((pos = stdoutRemainder_.find('\n')) != std::string::npos) {
                std::string line = stdoutRemainder_.substr(0, pos);
                if (!line.empty() && line.back() == '\r') line.pop_back();
                lines_.push_back(std::move(line));
                stdoutRemainder_.erase(0, pos + 1);
            }
        }
        queueCv_.notify_all();
    }
    {
        std::lock_guard<std::mutex> lk(queueMutex_);
        if (!stdoutRemainder_.empty()) {
            if (stdoutRemainder_.back() == '\r') stdoutRemainder_.pop_back();
            lines_.push_back(std::move(stdoutRemainder_));
            stdoutRemainder_.clear();
        }
        eof_.store(true);
    }
    queueCv_.notify_all();
}

void Process::stderrLoop() {
    char buf[4096];
    int fd = stderrFd_;
    while (fd >= 0) {
        ssize_t n = ::read(fd, buf, sizeof(buf));
        if (n < 0) {
            if (errno == EINTR) continue;
            break;
        }
        if (n == 0) break;
        std::lock_guard<std::mutex> lk(stderrMutex_);
        stderrTail_.append(buf, static_cast<size_t>(n));
        constexpr size_t kMaxTail = 4096;
        if (stderrTail_.size() > kMaxTail) {
            stderrTail_.erase(0, stderrTail_.size() - kMaxTail);
        }
    }
}

void Process::shutdown(int graceMs) {
    if (!started_) return;
    if (isRunning() && graceMs > 0) {
        auto deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(graceMs);
        while (std::chrono::steady_clock::now() < deadline) {
            if (!isRunning()) break;
            std::this_thread::sleep_for(std::chrono::milliseconds(10));
        }
    }
    {
        std::lock_guard<std::mutex> lk(writeMutex_);
        closeFd(stdinFd_);
    }
    if (isRunning()) {
        ::kill(static_cast<pid_t>(pid_), SIGTERM);
        for (int i = 0; i < 50 && isRunning(); ++i) {
            std::this_thread::sleep_for(std::chrono::milliseconds(10));
        }
        if (isRunning()) {
            ::kill(static_cast<pid_t>(pid_), SIGKILL);
            int status = 0;
            ::waitpid(static_cast<pid_t>(pid_), &status, 0);
            exited_.store(true);
        }
    }
    if (stdoutThread_.joinable()) stdoutThread_.join();
    if (stderrThread_.joinable()) stderrThread_.join();
    closeFd(stdoutFd_);
    closeFd(stderrFd_);
    started_ = false;
    pid_ = 0;
    eof_.store(true);
    exited_.store(true);
}

#endif

}  // namespace maxxen
