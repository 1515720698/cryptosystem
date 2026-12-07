#include "sdf.h"
#include <gmssl/sm3.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

typedef struct {
    int initialized;
    unsigned int alg_id;
    unsigned char *buf;
    size_t len;
    size_t cap;
} SDF_HASH_CTX;

typedef struct {
    unsigned int magic;
} SDF_DEVICE_CTX;

typedef struct {
    unsigned int magic;
    SDF_DEVICE_CTX *dev;
    SDF_HASH_CTX hash_ctx;
} SDF_SESSION_CTX;

#define SDF_DEV_MAGIC 0x53444644u /* "SDFD" */
#define SDF_SES_MAGIC 0x53444653u /* "SDFS" */

static void hash_ctx_reset(SDF_HASH_CTX *ctx)
{
    if (ctx == NULL) {
        return;
    }
    if (ctx->buf != NULL) {
        if (ctx->cap > 0) {
            memset(ctx->buf, 0, ctx->cap);
        }
        free(ctx->buf);
    }
    ctx->buf = NULL;
    ctx->len = 0;
    ctx->cap = 0;
    ctx->alg_id = 0;
    ctx->initialized = 0;
}

/*
 * 私有函数：基于 GmSSL SM3 算法计算输入数据的 32 字节杂凑值
 */
static int sm3Hash(const unsigned char *data,
                   size_t dataLen,
                   unsigned char *hash,
                   unsigned int *hashLen)
{
    if (hash == NULL || hashLen == NULL) {
        return SDR_OUTARGERR;
    }
    if (dataLen > 0 && data == NULL) {
        return SDR_INARGERR;
    }
    if (*hashLen > 0 && *hashLen < SM3_DIGEST_SIZE) {
        return SDR_NOBUFFER;
    }

    SM3_CTX ctx;
    sm3_init(&ctx);
    if (dataLen > 0) {
        sm3_update(&ctx, data, dataLen);
    }
    sm3_finish(&ctx, hash);
    memset(&ctx, 0, sizeof(ctx));

    *hashLen = SM3_DIGEST_SIZE;
    return SDR_OK;
}

/* ********************************
 * 设备管理
 * ********************************/

int SDF_OpenDevice(void **phDeviceHandle)
{
    if (phDeviceHandle == NULL) {
        return SDR_OUTARGERR;
    }

    SDF_DEVICE_CTX *dev = (SDF_DEVICE_CTX *)calloc(1, sizeof(SDF_DEVICE_CTX));
    if (dev == NULL) {
        return SDR_UNKNOWERR;
    }
    dev->magic = SDF_DEV_MAGIC;
    *phDeviceHandle = dev;
    return SDR_OK;
}

int SDF_CloseDevice(void *hDeviceHandle)
{
    if (hDeviceHandle == NULL) {
        return SDR_INARGERR;
    }
    SDF_DEVICE_CTX *dev = (SDF_DEVICE_CTX *)hDeviceHandle;
    if (dev->magic != SDF_DEV_MAGIC) {
        return SDR_INARGERR;
    }
    dev->magic = 0;
    free(dev);
    return SDR_OK;
}

int SDF_OpenSession(void *hDeviceHandle, void **phSessionHandle)
{
    if (hDeviceHandle == NULL) {
        return SDR_INARGERR;
    }
    if (phSessionHandle == NULL) {
        return SDR_OUTARGERR;
    }

    SDF_DEVICE_CTX *dev = (SDF_DEVICE_CTX *)hDeviceHandle;
    if (dev->magic != SDF_DEV_MAGIC) {
        return SDR_INARGERR;
    }

    SDF_SESSION_CTX *ses = (SDF_SESSION_CTX *)calloc(1, sizeof(SDF_SESSION_CTX));
    if (ses == NULL) {
        return SDR_UNKNOWERR;
    }
    ses->magic = SDF_SES_MAGIC;
    ses->dev = dev;
    *phSessionHandle = ses;
    return SDR_OK;
}

int SDF_CloseSession(void *hSessionHandle)
{
    if (hSessionHandle == NULL) {
        return SDR_INARGERR;
    }
    SDF_SESSION_CTX *ses = (SDF_SESSION_CTX *)hSessionHandle;
    if (ses->magic != SDF_SES_MAGIC) {
        return SDR_INARGERR;
    }
    hash_ctx_reset(&ses->hash_ctx);
    ses->magic = 0;
    ses->dev = NULL;
    free(ses);
    return SDR_OK;
}

int SDF_GetDeviceInfo(void *hSessionHandle, DEVICEINFO *pstDeviceInfo)
{
    if (hSessionHandle == NULL) {
        return SDR_INARGERR;
    }
    if (pstDeviceInfo == NULL) {
        return SDR_OUTARGERR;
    }
    SDF_SESSION_CTX *ses = (SDF_SESSION_CTX *)hSessionHandle;
    if (ses->magic != SDF_SES_MAGIC) {
        return SDR_INARGERR;
    }

    DEVICEINFO di;
    memset(&di, 0, sizeof(di));
    strncpy((char *)di.IssuerName, "RocSDF-GmSSL", sizeof(di.IssuerName) - 1);
    strncpy((char *)di.DeviceName, "SDFBESTI181x", sizeof(di.DeviceName) - 1);
    strncpy((char *)di.DeviceSerial, "202413280001", sizeof(di.DeviceSerial) - 1);
    di.DeviceVersion = 1;
    di.StandardVersion = 2;
    di.HashAlgAbility = SGD_SM3;
    di.BufferSize = 65536;

    *pstDeviceInfo = di;
    return SDR_OK;
}

int SDF_GenerateRandom(void *hSessionHandle, unsigned int uiLength, unsigned char *pucRandom)
{
    if (hSessionHandle == NULL) {
        return SDR_INARGERR;
    }
    if (pucRandom == NULL) {
        return SDR_OUTARGERR;
    }

    srand((unsigned int)time(NULL));
    for (unsigned int i = 0; i < uiLength; i++) {
        pucRandom[i] = (unsigned char)(rand() & 0xFF);
    }
    return SDR_OK;
}

/* ********************************
 * 杂凑运算接口 (GM/T 0018)
 * ********************************/

int SDF_HashInit(void *hSessionHandle,
                 unsigned int uiAlgID,
                 ECCrefPublicKey *pucPublicKey,
                 unsigned char *pucID,
                 unsigned int uiIDLength)
{
    if (hSessionHandle == NULL) {
        return SDR_INARGERR;
    }
    SDF_SESSION_CTX *ses = (SDF_SESSION_CTX *)hSessionHandle;
    if (ses->magic != SDF_SES_MAGIC) {
        return SDR_INARGERR;
    }
    if (uiAlgID != SGD_SM3) {
        return SDR_ALGNOTSUPPORT;
    }
    if (uiIDLength > 0 && pucID == NULL) {
        return SDR_INARGERR;
    }
    if (pucPublicKey != NULL) {
        /* 仅当未传公钥时做纯 SM3 杂凑；若传公钥须同时提供有效 ID */
        if (pucID == NULL || uiIDLength == 0) {
            return SDR_INARGERR;
        }
        return SDR_NOTSUPPORT;
    }

    hash_ctx_reset(&ses->hash_ctx);
    ses->hash_ctx.initialized = 1;
    ses->hash_ctx.alg_id = uiAlgID;
    return SDR_OK;
}

int SDF_HashUpdate(void *hSessionHandle,
                   unsigned char *pucData,
                   unsigned int uiDataLength)
{
    if (hSessionHandle == NULL) {
        return SDR_INARGERR;
    }
    SDF_SESSION_CTX *ses = (SDF_SESSION_CTX *)hSessionHandle;
    if (ses->magic != SDF_SES_MAGIC) {
        return SDR_INARGERR;
    }
    if (!ses->hash_ctx.initialized) {
        return SDR_STEPERR;
    }
    if (uiDataLength > 0 && pucData == NULL) {
        return SDR_INARGERR;
    }
    if (uiDataLength == 0) {
        return SDR_OK;
    }

    size_t add_len = (size_t)uiDataLength;
    if (ses->hash_ctx.len > SIZE_MAX - add_len) {
        return SDR_NOBUFFER;
    }
    size_t needed = ses->hash_ctx.len + add_len;

    if (needed > ses->hash_ctx.cap) {
        size_t new_cap = (ses->hash_ctx.cap == 0) ? 128 : ses->hash_ctx.cap;
        while (new_cap < needed) {
            if (new_cap > SIZE_MAX / 2) {
                new_cap = needed;
                break;
            }
            new_cap *= 2;
        }
        unsigned char *new_buf = (unsigned char *)realloc(ses->hash_ctx.buf, new_cap);
        if (new_buf == NULL) {
            return SDR_UNKNOWERR;
        }
        ses->hash_ctx.buf = new_buf;
        ses->hash_ctx.cap = new_cap;
    }

    memcpy(ses->hash_ctx.buf + ses->hash_ctx.len, pucData, add_len);
    ses->hash_ctx.len = needed;
    return SDR_OK;
}

int SDF_HashFinal(void *hSessionHandle,
                  unsigned char *pucHash,
                  unsigned int *puiHashLength)
{
    if (hSessionHandle == NULL) {
        return SDR_INARGERR;
    }
    SDF_SESSION_CTX *ses = (SDF_SESSION_CTX *)hSessionHandle;
    if (ses->magic != SDF_SES_MAGIC) {
        return SDR_INARGERR;
    }
    if (!ses->hash_ctx.initialized) {
        return SDR_STEPERR;
    }
    if (pucHash == NULL || puiHashLength == NULL) {
        return SDR_OUTARGERR;
    }
    if (*puiHashLength > 0 && *puiHashLength < SM3_DIGEST_SIZE) {
        return SDR_NOBUFFER;
    }

    int ret = sm3Hash(ses->hash_ctx.buf, ses->hash_ctx.len, pucHash, puiHashLength);
    hash_ctx_reset(&ses->hash_ctx);
    return ret;
}
