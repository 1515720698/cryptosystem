#include "sdf.h"
#include <assert.h>
#include <dlfcn.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

/* ---------- Vendor SDF (Key 1: HSC32TU) dynamic types ---------- */
typedef unsigned int  V_SGD_RV;
typedef void         *V_SGD_HANDLE;
typedef unsigned char V_SGD_UCHAR;
typedef unsigned int  V_SGD_UINT32;

typedef V_SGD_RV (*fn_V_SDF_OpenDevice)(V_SGD_HANDLE *phDeviceHandle);
typedef V_SGD_RV (*fn_V_SDF_CloseDevice)(V_SGD_HANDLE hDeviceHandle);
typedef V_SGD_RV (*fn_V_SDF_OpenSession)(V_SGD_HANDLE hDeviceHandle, V_SGD_HANDLE *phSessionHandle);
typedef V_SGD_RV (*fn_V_SDF_CloseSession)(V_SGD_HANDLE hSessionHandle);
typedef V_SGD_RV (*fn_V_SDF_HashInit)(V_SGD_HANDLE hSessionHandle, V_SGD_UINT32 uiAlgID, void *pucPublicKey, V_SGD_UCHAR *pucID, V_SGD_UINT32 uiIDLength);
typedef V_SGD_RV (*fn_V_SDF_HashUpdate)(V_SGD_HANDLE hSessionHandle, V_SGD_UCHAR *pucData, V_SGD_UINT32 uiDataLength);
typedef V_SGD_RV (*fn_V_SDF_HashFinal)(V_SGD_HANDLE hSessionHandle, V_SGD_UCHAR *pucHash, V_SGD_UINT32 *puiHashLength);

/* ---------- Vendor SKF (Key 2: Longmai GM3000) dynamic types ---------- */
typedef uint32_t (*fn_SKF_EnumDev)(int bPresent, char *szNameList, uint32_t *pulSize);
typedef uint32_t (*fn_SKF_ConnectDev)(const char *szName, void **phDev);
typedef uint32_t (*fn_SKF_DisConnectDev)(void *hDev);
typedef uint32_t (*fn_SKF_DigestInit)(void *hDev, uint32_t ulAlgID, void *pPubKey, uint8_t *pucID, uint32_t ulIDLen, void **phHash);
typedef uint32_t (*fn_SKF_DigestUpdate)(void *hHash, uint8_t *pbData, uint32_t ulDataLen);
typedef uint32_t (*fn_SKF_DigestFinal)(void *hHash, uint8_t *pHashData, uint32_t *pulHashLen);
typedef uint32_t (*fn_SKF_CloseHandle)(void *hHandle);

static void print_digest(const char *label, const unsigned char *buf, unsigned int len)
{
    printf("%-28s (%uB): ", label, len);
    for (unsigned int i = 0; i < len; i++) {
        printf("%02x", buf[i]);
    }
    putchar('\n');
}

static void compute_local_gmssl_sdf(const char *msg, unsigned char out[32])
{
    void *hDev = NULL;
    void *hSes = NULL;
    unsigned int out_len = 32;

    assert(SDF_OpenDevice(&hDev) == SDR_OK);
    assert(SDF_OpenSession(hDev, &hSes) == SDR_OK);
    assert(SDF_HashInit(hSes, SGD_SM3, NULL, NULL, 0) == SDR_OK);
    assert(SDF_HashUpdate(hSes, (unsigned char *)msg, (unsigned int)strlen(msg)) == SDR_OK);
    assert(SDF_HashFinal(hSes, out, &out_len) == SDR_OK && out_len == 32);
    assert(SDF_CloseSession(hSes) == SDR_OK);
    assert(SDF_CloseDevice(hDev) == SDR_OK);
}

static void compute_key1_hsc32tu_sdf(const char *msg, unsigned char out[32])
{
    void *lib = dlopen("./libs/libhsctu_guomi_vpn.so", RTLD_NOW);
    assert(lib != NULL);

    fn_V_SDF_OpenDevice   pOpenDev   = (fn_V_SDF_OpenDevice)(uintptr_t)dlsym(lib, "SDF_OpenDevice");
    fn_V_SDF_CloseDevice  pCloseDev  = (fn_V_SDF_CloseDevice)(uintptr_t)dlsym(lib, "SDF_CloseDevice");
    fn_V_SDF_OpenSession  pOpenSes   = (fn_V_SDF_OpenSession)(uintptr_t)dlsym(lib, "SDF_OpenSession");
    fn_V_SDF_CloseSession pCloseSes  = (fn_V_SDF_CloseSession)(uintptr_t)dlsym(lib, "SDF_CloseSession");
    fn_V_SDF_HashInit     pHashInit  = (fn_V_SDF_HashInit)(uintptr_t)dlsym(lib, "SDF_HashInit");
    fn_V_SDF_HashUpdate   pHashUpd   = (fn_V_SDF_HashUpdate)(uintptr_t)dlsym(lib, "SDF_HashUpdate");
    fn_V_SDF_HashFinal    pHashFin   = (fn_V_SDF_HashFinal)(uintptr_t)dlsym(lib, "SDF_HashFinal");
    assert(pOpenDev && pCloseDev && pOpenSes && pCloseSes && pHashInit && pHashUpd && pHashFin);

    V_SGD_HANDLE hDev = NULL;
    V_SGD_HANDLE hSes = NULL;
    V_SGD_UINT32 out_len = 64;
    unsigned char buf[64] = {0};

#define V_HSC32TU_SGD_SM3 0x00000000u

    assert(pOpenDev(&hDev) == 0);
    assert(pOpenSes(hDev, &hSes) == 0);
    assert(pHashInit(hSes, V_HSC32TU_SGD_SM3, NULL, NULL, 0) == 0);
    assert(pHashUpd(hSes, (V_SGD_UCHAR *)msg, (V_SGD_UINT32)strlen(msg)) == 0);
    assert(pHashFin(hSes, buf, &out_len) == 0 && out_len == 32);
    memcpy(out, buf, 32);

    assert(pCloseSes(hSes) == 0);
    assert(pCloseDev(hDev) == 0);
    dlclose(lib);
}

static void compute_key2_gm3000_skf(const char *msg, unsigned char out[32])
{
    void *lib = dlopen("./libs/libgm3000.1.0.so", RTLD_NOW);
    assert(lib != NULL);

    fn_SKF_EnumDev       pEnumDev   = (fn_SKF_EnumDev)(uintptr_t)dlsym(lib, "SKF_EnumDev");
    fn_SKF_ConnectDev    pConnDev   = (fn_SKF_ConnectDev)(uintptr_t)dlsym(lib, "SKF_ConnectDev");
    fn_SKF_DisConnectDev pDiscDev   = (fn_SKF_DisConnectDev)(uintptr_t)dlsym(lib, "SKF_DisConnectDev");
    fn_SKF_DigestInit    pDigInit   = (fn_SKF_DigestInit)(uintptr_t)dlsym(lib, "SKF_DigestInit");
    fn_SKF_DigestUpdate  pDigUpd    = (fn_SKF_DigestUpdate)(uintptr_t)dlsym(lib, "SKF_DigestUpdate");
    fn_SKF_DigestFinal   pDigFin    = (fn_SKF_DigestFinal)(uintptr_t)dlsym(lib, "SKF_DigestFinal");
    fn_SKF_CloseHandle   pCloseH    = (fn_SKF_CloseHandle)(uintptr_t)dlsym(lib, "SKF_CloseHandle");
    assert(pEnumDev && pConnDev && pDiscDev && pDigInit && pDigUpd && pDigFin && pCloseH);

    char dev_names[256] = {0};
    uint32_t name_len = sizeof(dev_names);
    assert(pEnumDev(1, dev_names, &name_len) == 0 && strlen(dev_names) > 0);

    void *hDev = NULL;
    void *hHash = NULL;
    uint32_t out_len = 64;
    uint8_t buf[64] = {0};

    assert(pConnDev(dev_names, &hDev) == 0);
    assert(pDigInit(hDev, SGD_SM3, NULL, NULL, 0, &hHash) == 0);
    assert(pDigUpd(hHash, (uint8_t *)msg, (uint32_t)strlen(msg)) == 0);
    assert(pDigFin(hHash, buf, &out_len) == 0 && out_len == 32);
    memcpy(out, buf, 32);

    assert(pCloseH(hHash) == 0);
    assert(pDiscDev(hDev) == 0);
    dlclose(lib);
}

static void verify_same_content(const char *title, const char *msg)
{
    unsigned char h_sw[32], h_key1[32], h_key2[32];

    printf("--- Verify Content: %s (len=%zu) ---\n", title, strlen(msg));
    compute_local_gmssl_sdf(msg, h_sw);
    compute_key1_hsc32tu_sdf(msg, h_key1);
    compute_key2_gm3000_skf(msg, h_key2);

    print_digest("Local sdf.c (GmSSL SM3)", h_sw, 32);
    print_digest("Key 1 (HSC32TU 096e:082e)", h_key1, 32);
    print_digest("Key 2 (GM3000  055c:db08)", h_key2, 32);

    assert(memcmp(h_sw, h_key1, 32) == 0);
    assert(memcmp(h_sw, h_key2, 32) == 0);
    printf("Match verified: Local sdf.c == Key 1 (HSC32TU) == Key 2 (GM3000).\n\n");
}

int main(void)
{
    verify_same_content("\"abc\"", "abc");
    verify_same_content("64-byte \"abcd...\"",
                        "abcdabcdabcdabcdabcdabcdabcdabcdabcdabcdabcdabcdabcdabcdabcdabcd");
    verify_same_content("student-id-msg", "20241328-caimaojun-sm3-sdf");

    printf("All dual-UKey hardware SM3 cross-verification tests PASSED.\n");
    return 0;
}
