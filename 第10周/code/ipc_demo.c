#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

static volatile sig_atomic_t g_got_alarm = 0;
static volatile sig_atomic_t g_got_usr1 = 0;

static void handle_sigalrm(int sig)
{
    (void)sig;
    g_got_alarm = 1;
}

static void handle_sigusr1(int sig)
{
    (void)sig;
    g_got_usr1 = 1;
}

static int install_handler(int sig, void (*handler)(int), int flags)
{
    struct sigaction sa;
    memset(&sa, 0, sizeof(sa));
    sa.sa_handler = handler;
    sigemptyset(&sa.sa_mask);
    sa.sa_flags = flags;
    return sigaction(sig, &sa, NULL);
}

static int wait_child(pid_t pid, int *exit_code)
{
    int status = 0;
    pid_t ret;
    do {
        ret = waitpid(pid, &status, 0);
    } while (ret == -1 && errno == EINTR);
    if (ret == -1) {
        perror("waitpid");
        return -1;
    }
    if (WIFEXITED(status)) {
        *exit_code = WEXITSTATUS(status);
        return 0;
    }
    if (WIFSIGNALED(status)) {
        *exit_code = 128 + WTERMSIG(status);
        return 0;
    }
    return -1;
}

/* Mode 1: fork + fileno + dup2 + execl + waitpid */
static int run_redirect(const char *out_path, const char *msg)
{
    FILE *fp = fopen(out_path, "w");
    if (!fp) {
        perror("fopen");
        return 1;
    }
    int fd = fileno(fp);
    printf("parent_stdout_before_fork=console opened_fd=%d\n", fd);
    fflush(stdout);

    pid_t pid = fork();
    if (pid < 0) {
        perror("fork");
        fclose(fp);
        return 1;
    }
    if (pid == 0) {
        if (dup2(fd, STDOUT_FILENO) == -1) {
            perror("dup2");
            _exit(126);
        }
        fclose(fp);
        execl("/bin/echo", "echo", msg, (char *)NULL);
        perror("execl");
        _exit(127);
    }

    fclose(fp);
    int code = -1;
    if (wait_child(pid, &code) != 0) {
        return 1;
    }
    printf("parent_stdout_after_wait=console child_exit=%d\n", code);
    return code == 0 ? 0 : 1;
}

/* Mode 2 & 3: pipe + fork + dup2; keep_write_open=1 reproduces missing close(fd[1]) hang */
static int run_pipe(int keep_write_open)
{
    int fd[2];
    if (pipe(fd) == -1) {
        perror("pipe");
        return 1;
    }

    if (keep_write_open) {
        g_got_alarm = 0;
        if (install_handler(SIGALRM, handle_sigalrm, 0) == -1) {
            perror("sigaction");
            close(fd[0]);
            close(fd[1]);
            return 1;
        }
    }

    pid_t pid = fork();
    if (pid < 0) {
        perror("fork");
        close(fd[0]);
        close(fd[1]);
        return 1;
    }

    if (pid == 0) {
        close(fd[0]);
        if (dup2(fd[1], STDOUT_FILENO) == -1) {
            perror("dup2");
            _exit(126);
        }
        close(fd[1]);
        execl("/bin/sh", "sh", "-c", "printf 'msg1:SM3\\nmsg2:SM4\\n'", (char *)NULL);
        perror("execl");
        _exit(127);
    }

    if (!keep_write_open) {
        close(fd[1]);
    } else {
        alarm(1);
    }

    char buf[256];
    size_t total = 0;
    int eof_seen = 0;
    int timed_out = 0;

    for (;;) {
        ssize_t n = read(fd[0], buf + total, sizeof(buf) - 1 - total);
        if (n > 0) {
            total += (size_t)n;
            if (total >= sizeof(buf) - 1) {
                break;
            }
            continue;
        }
        if (n == 0) {
            eof_seen = 1;
            break;
        }
        if (errno == EINTR && g_got_alarm) {
            timed_out = 1;
            break;
        }
        perror("read");
        break;
    }

    buf[total] = '\0';
    if (keep_write_open) {
        alarm(0);
        close(fd[1]);
    }
    close(fd[0]);

    int code = -1;
    if (wait_child(pid, &code) != 0) {
        return 1;
    }

    printf("keep_write_open=%d bytes=%zu eof_seen=%d alarm_interrupted=%d child_exit=%d\n",
           keep_write_open, total, eof_seen, timed_out, code);
    printf("received:\n%s", buf);
    return keep_write_open ? (timed_out ? 0 : 1) : (eof_seen && code == 0 ? 0 : 1);
}

/* Mode 4: sigaction + raise + alarm */
static int run_signal_demo(void)
{
    g_got_usr1 = 0;
    g_got_alarm = 0;

    if (install_handler(SIGUSR1, handle_sigusr1, 0) == -1 ||
        install_handler(SIGALRM, handle_sigalrm, 0) == -1) {
        perror("sigaction");
        return 1;
    }

    raise(SIGUSR1);
    printf("after_raise got_usr1=%d\n", (int)g_got_usr1);

    alarm(1);
    while (!g_got_alarm) {
        pause();
    }
    printf("after_alarm got_alarm=%d\n", (int)g_got_alarm);
    return (g_got_usr1 && g_got_alarm) ? 0 : 1;
}

int main(int argc, char **argv)
{
    if (argc < 2) {
        fprintf(stderr, "Usage: %s <redirect <file> <msg> | pipe-ok | pipe-leak | signal>\n", argv[0]);
        return 2;
    }
    if (strcmp(argv[1], "redirect") == 0) {
        if (argc < 4) {
            fprintf(stderr, "redirect requires <file> <msg>\n");
            return 2;
        }
        return run_redirect(argv[2], argv[3]);
    }
    if (strcmp(argv[1], "pipe-ok") == 0) {
        return run_pipe(0);
    }
    if (strcmp(argv[1], "pipe-leak") == 0) {
        return run_pipe(1);
    }
    if (strcmp(argv[1], "signal") == 0) {
        return run_signal_demo();
    }
    fprintf(stderr, "Unknown mode: %s\n", argv[1]);
    return 2;
}
