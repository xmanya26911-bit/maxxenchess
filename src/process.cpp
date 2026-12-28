#include "maxxen/process.hpp"

#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>

#include <algorithm>
#include <chrono>
#include <vector>

namespace maxxen {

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

    // Parent must not keep child ends of the pipes.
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

}  // namespace maxxen
