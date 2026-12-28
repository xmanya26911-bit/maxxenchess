#pragma once

#include <atomic>
#include <condition_variable>
#include <cstdint>
#include <deque>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

namespace maxxen {

enum class LineResult { Line, Timeout, Eof };

// Owns a child process with stdin/stdout/stderr pipes and a background reader thread.
class Process {
public:
    Process() = default;
    ~Process();
    Process(const Process&) = delete;
    Process& operator=(const Process&) = delete;

    // Starts a child process. exePath and workDir are UTF-8 strings. args are passed as argv[1..].
    bool start(const std::string& exePath,
               const std::vector<std::string>& args,
               const std::string& workDir,
               std::string& err);

    bool sendLine(const std::string& line);
    LineResult waitLine(std::string& out, int timeoutMs);
    bool isRunning() const;
    bool eof() const { return eof_.load(); }
    uint32_t pid() const { return pid_; }
    std::string stderrTail() const;

    // Asks process to exit gracefully (caller usually sends "quit" first), then terminates and joins threads.
    void shutdown(int graceMs = 1200);

private:
    void stdoutLoop();
    void stderrLoop();

    void* hProcess_ = nullptr;
    void* hThread_ = nullptr;
    void* hStdinWrite_ = nullptr;
    void* hStdoutRead_ = nullptr;
    void* hStderrRead_ = nullptr;
#ifndef _WIN32
    int stdinFd_ = -1;
    int stdoutFd_ = -1;
    int stderrFd_ = -1;
    mutable std::atomic<bool> exited_{false};
#endif

    std::thread stdoutThread_;
    std::thread stderrThread_;

    mutable std::mutex writeMutex_;
    mutable std::mutex queueMutex_;
    mutable std::mutex stderrMutex_;

    std::condition_variable queueCv_;
    std::deque<std::string> lines_;
    std::string stdoutRemainder_;
    std::atomic<bool> eof_{false};
    std::string stderrTail_;
    uint32_t pid_ = 0;
    bool started_ = false;
};

}  // namespace maxxen
