#include "lab.h"
#include <gmssl/sm3.h>

int lab_sm3(const uint8_t *in, size_t len, uint8_t *out, size_t cap)
{
    SM3_CTX ctx;
    if ((!in && len) || !out) return LAB_ARG;
    if (cap < LAB_SM3_SIZE) return LAB_BUFFER;
    sm3_init(&ctx);
    if (len) sm3_update(&ctx, in, len);
    sm3_finish(&ctx, out);
    return LAB_OK;
}
