#define _GNU_SOURCE
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

int main(void) {
    char exe[PATH_MAX];
    ssize_t n = readlink("/proc/self/exe", exe, sizeof(exe)-1);
    if (n < 0) {
        fprintf(stderr, "Could not locate launcher: %s\n", strerror(errno));
        return 1;
    }
    exe[n] = '\0';
    char *slash = strrchr(exe, '/');
    if (!slash) return 1;
    *slash = '\0';
    if (chdir(exe) != 0) {
        fprintf(stderr, "Could not open game folder: %s\n", strerror(errno));
        return 1;
    }
    char script[PATH_MAX];
    snprintf(script, sizeof(script), "%s/arundel_tower_ironband.py", exe);
    execlp("python3", "python3", script, (char*)NULL);
    fprintf(stderr, "Could not start Python 3: %s\n", strerror(errno));
    return 1;
}
