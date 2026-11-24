#ifndef LAB_INTERNAL_H
#define LAB_INTERNAL_H

#include "lab.h"
#include <gmssl/sm2.h>

struct lab_session {
    struct { int used; SM2_KEY key; } sm2[LAB_KEY_SLOTS + 1];
    struct { int used; uint8_t key[LAB_SM4_KEY_SIZE]; } sm4[LAB_KEY_SLOTS + 1];
};

static inline int lab_valid_slot(const LAB_SESSION *s, unsigned slot)
{
    return s && slot > 0 && slot <= LAB_KEY_SLOTS;
}

#endif
