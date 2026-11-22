#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <stdio.h>
#include <sys/wait.h>
#include <unistd.h>

int main(int argc, char **argv)
{
    const char *path = argc > 1 ? argv[1] : "/bin/false";
    pid_t child = fork();
    if (child < 0) {
        perror("fork");
        return 1;
    }
    if (child == 0) {
        execl(path, path, (char *)NULL);
        perror("execl");
        _exit(127);
    }

    int status;
    pid_t result;
    do {
        result = waitpid(child, &status, 0);
    } while (result == -1 && errno == EINTR);
    if (result == -1) {
        perror("waitpid");
        return 1;
    }
    if (WIFEXITED(status))
        printf("child_exit=%d\n", WEXITSTATUS(status));
    else if (WIFSIGNALED(status))
        printf("child_signal=%d\n", WTERMSIG(status));
    return 0;
}
