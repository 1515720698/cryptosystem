#ifndef __SDF_H
#define __SDF_H

/* 杂凑算法标识 (GM/T 0018) */
#define SGD_SM3             0x00000001u

/* ECC 公钥结构定义 */
#define ECCref_MAX_BITS     256
#define ECCref_MAX_LEN      ((ECCref_MAX_BITS + 7) / 8)

typedef struct ECCrefPublicKey_st {
    unsigned int bits;
    unsigned char x[ECCref_MAX_LEN];
    unsigned char y[ECCref_MAX_LEN];
} ECCrefPublicKey;

/* 定义设备信息结构 */
typedef struct DeviceInfo_st {
    unsigned char IssuerName[40]; /* 设备生产厂商名称 */
    unsigned char DeviceName[16];
    unsigned char DeviceSerial[16];
    unsigned int DeviceVersion;
    unsigned int StandardVersion;
    unsigned int AsymAlgAbility[2];
    unsigned int SymAlgAbilty;
    unsigned int HashAlgAbility;
    unsigned int BufferSize;
} DEVICEINFO;

/* 错误码定义 (GM/T 0018) */
#define SDR_OK              0x00000000  /* 操作成功 */
#define SDR_BASE            0x01000000
#define SDR_UNKNOWERR       (SDR_BASE + 0x00000001)
#define SDR_NOTSUPPORT      (SDR_BASE + 0x00000002)
#define SDR_ALGNOTSUPPORT   (SDR_BASE + 0x00000009)
#define SDR_STEPERR         (SDR_BASE + 0x00000010)
#define SDR_NOBUFFER        (SDR_BASE + 0x0000001C)
#define SDR_INARGERR        (SDR_BASE + 0x0000001D)
#define SDR_OUTARGERR       (SDR_BASE + 0x0000001E)

/* ********************************
 * 设备管理
 * ********************************/

int SDF_OpenDevice(void **phDeviceHandle);
int SDF_CloseDevice(void *hDeviceHandle);
int SDF_OpenSession(void *hDeviceHandle, void **phSessionHandle);
int SDF_CloseSession(void *hSessionHandle);
int SDF_GetDeviceInfo(void *hSessionHandle, DEVICEINFO *pstDeviceInfo);
int SDF_GenerateRandom(void *hSessionHandle, unsigned int uiLength, unsigned char *pucRandom);

/* ********************************
 * 杂凑运算 (GM/T 0018)
 * ********************************/

int SDF_HashInit(void *hSessionHandle,
                 unsigned int uiAlgID,
                 ECCrefPublicKey *pucPublicKey,
                 unsigned char *pucID,
                 unsigned int uiIDLength);

int SDF_HashUpdate(void *hSessionHandle,
                   unsigned char *pucData,
                   unsigned int uiDataLength);

int SDF_HashFinal(void *hSessionHandle,
                  unsigned char *pucHash,
                  unsigned int *puiHashLength);

#endif
