#include "utils.h"
#include <string.h>

static const char HStr[] = {
    '0', '1', '2', '3', '4', '5', '6', '7',
    '8', '9', 'A', 'B', 'C', 'D', 'E', 'F'
};

char Hex2Char(int i)
{
    if (i < 0 || i > 15) {
        return '?';
    }
    return HStr[i];
}

int BitStrToOctetStr(const char *bits, size_t blen, uint8_t *out, size_t *mlen)
{
    if (mlen == NULL) {
        return -1;
    }
    if (blen == 0) {
        *mlen = 0;
        return 0;
    }
    if (bits == NULL || out == NULL) {
        return -1;
    }

    for (size_t k = 0; k < blen; k++) {
        if (bits[k] != '0' && bits[k] != '1') {
            return -1;
        }
    }

    size_t out_len = (blen + 7u) / 8u;
    size_t pad = (8u - (blen % 8u)) % 8u;

    memset(out, 0, out_len);
    for (size_t k = 0; k < blen; k++) {
        if (bits[k] == '1') {
            size_t pos = pad + k;
            out[pos / 8u] |= (uint8_t)(1u << (7u - (pos % 8u)));
        }
    }

    *mlen = out_len;
    return 0;
}

int OctetStrToBitStr(const uint8_t *in, size_t mlen, char *bits, size_t *blen)
{
    if (bits == NULL || (mlen > 0 && in == NULL)) {
        return -1;
    }
    if (mlen > (SIZE_MAX - 1u) / 8u) {
        return -1;
    }

    for (size_t i = 0; i < mlen; i++) {
        for (size_t j = 0; j < 8u; j++) {
            bits[8u * i + j] = ((in[i] >> (7u - j)) & 1u) ? '1' : '0';
        }
    }
    bits[8u * mlen] = '\0';

    if (blen != NULL) {
        *blen = 8u * mlen;
    }
    return 0;
}

int IntToOctetStr(uint64_t x, size_t mlen, uint8_t *out)
{
    if (out == NULL || mlen == 0) {
        return -1;
    }
    if (mlen < sizeof(uint64_t) && (x >> (8u * mlen)) != 0) {
        return -1;
    }

    for (size_t i = mlen; i > 0; i--) {
        out[i - 1u] = (uint8_t)(x & 0xFFu);
        x >>= 8u;
    }
    return 0;
}

int OctetStrToInt(const uint8_t *in, size_t mlen, uint64_t *x)
{
    if (in == NULL || x == NULL || mlen == 0) {
        return -1;
    }

    uint64_t val = 0;
    for (size_t i = 0; i < mlen; i++) {
        if (val > (UINT64_MAX >> 8u)) {
            return -1;
        }
        val = (val << 8u) | (uint64_t)in[i];
    }

    *x = val;
    return 0;
}
