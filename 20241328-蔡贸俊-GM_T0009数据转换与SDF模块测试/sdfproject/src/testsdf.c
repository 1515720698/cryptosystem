#include <assert.h>
#include <dlfcn.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "utils.h"

/* ---------- Vendor SDF (HSC32TU) dynamic types ---------- */
typedef unsigned int  V_SGD_RV;
typedef void         *V_SGD_HANDLE;
typedef unsigned char V_SGD_UCHAR;
typedef unsigned int  V_SGD_UINT32;

typedef V_SGD_RV (*fn_SDF_OpenDevice)(V_SGD_HANDLE *phDeviceHandle);
typedef V_SGD_RV (*fn_SDF_CloseDevice)(V_SGD_HANDLE hDeviceHandle);
typedef V_SGD_RV (*fn_SDF_OpenSession)(V_SGD_HANDLE hDeviceHandle, V_SGD_HANDLE *phSessionHandle);
typedef V_SGD_RV (*fn_SDF_CloseSession)(V_SGD_HANDLE hSessionHandle);
typedef V_SGD_RV (*fn_SDF_GetDeviceSN)(V_SGD_HANDLE hSessionHandle, V_SGD_UCHAR *pucDevSN, V_SGD_UINT32 *puiDevSNLen);
typedef V_SGD_RV (*fn_SDF_GenerateRandom)(V_SGD_HANDLE hSessionHandle, V_SGD_UCHAR *pOutRand, V_SGD_UINT32 ulRandLen);

/* ---------- Vendor SKF (Longmai GM3000) dynamic types ---------- */
#pragma pack(push, 1)
typedef struct {
    uint8_t major;
    uint8_t minor;
} SKF_VERSION;

typedef struct {
    SKF_VERSION Version;
    char Manufacturer[64];
    char Issuer[64];
    char Label[32];
    char SerialNumber[32];
    SKF_VERSION HWVersion;
    SKF_VERSION FirmwareVersion;
    uint32_t AlgSymCap;
    uint32_t AlgAsymCap;
    uint32_t AlgHashCap;
    uint32_t DevAuthAlgId;
    uint32_t TotalSpace;
    uint32_t FreeSpace;
    uint32_t MaxECCBufferSize;
    uint32_t MaxBufferSize;
    uint8_t Reserved[64];
} SKF_DEVINFO;
#pragma pack(pop)

typedef uint32_t (*fn_SKF_EnumDev)(int bPresent, char *szNameList, uint32_t *pulSize);
typedef uint32_t (*fn_SKF_ConnectDev)(const char *szName, void **phDev);
typedef uint32_t (*fn_SKF_DisConnectDev)(void *hDev);
typedef uint32_t (*fn_SKF_GetDevInfo)(void *hDev, SKF_DEVINFO *pDevInfo);
typedef uint32_t (*fn_SKF_GenRandom)(void *hDev, uint8_t *pbRandom, uint32_t ulRandomLen);

static void print_hex(const char *label, const uint8_t *buf, size_t len)
{
    printf("%s (%zu bytes): ", label, len);
    for (size_t i = 0; i < len; i++) {
        putchar(Hex2Char((buf[i] >> 4) & 0x0F));
        putchar(Hex2Char(buf[i] & 0x0F));
        if (i + 1 < len) {
            putchar(' ');
        }
    }
    putchar('\n');
}

/* 对硬件 UKey 生成的 8 字节数据依次执行 6.2->6.1 与 6.4->6.3 转换并验证往返一致性 */
static void verify_ukey_random_conversions(const char *key_label, const uint8_t *rnd, size_t len)
{
    char bitstr[128];
    size_t blen = 0;
    uint8_t rt_bytes[16];
    size_t rt_mlen = 0;
    uint64_t val = 0;
    uint8_t int_bytes[16];

    assert(len == 8);
    print_hex(key_label, rnd, len);

    /* 6.2: 8位字节串 -> 位串 */
    assert(OctetStrToBitStr(rnd, len, bitstr, &blen) == 0);
    assert(blen == 64);
    printf("  [6.2] BitStr (%zu bits): %s\n", blen, bitstr);

    /* 6.1: 位串 -> 8位字节串 */
    assert(BitStrToOctetStr(bitstr, blen, rt_bytes, &rt_mlen) == 0);
    assert(rt_mlen == len);
    assert(memcmp(rt_bytes, rnd, len) == 0);
    printf("  [6.1] BitStr -> OctetStr round-trip matched.\n");

    /* 6.4: 8位字节串 -> 整数 */
    assert(OctetStrToInt(rnd, len, &val) == 0);
    printf("  [6.4] Integer: %" PRIu64 " (0x%016" PRIX64 ")\n", val, val);

    /* 6.3: 整数 -> 8位字节串 */
    assert(IntToOctetStr(val, len, int_bytes) == 0);
    assert(memcmp(int_bytes, rnd, len) == 0);
    printf("  [6.3] Int -> OctetStr round-trip matched.\n\n");
}

static void test_bitstr_to_octetstr(void)
{
    printf("=== [1] Test BitStrToOctetStr (GM/T 0009 6.1) ===\n");

    const char *bits1 = "101100101"; /* blen = 9, left pad 7 zeros -> 0x01 0x65 */
    uint8_t out1[8];
    size_t mlen1 = 0;
    const uint8_t expect1[] = {0x01, 0x65};

    assert(BitStrToOctetStr(bits1, strlen(bits1), out1, &mlen1) == 0);
    assert(mlen1 == 2);
    assert(memcmp(out1, expect1, mlen1) == 0);
    printf("Input bits : \"%s\" (blen=%zu)\n", bits1, strlen(bits1));
    print_hex("Output octets", out1, mlen1);

    const char *bits2 = "1100101011111110"; /* blen = 16 -> 0xCA 0xFE */
    uint8_t out2[8];
    size_t mlen2 = 0;
    const uint8_t expect2[] = {0xCA, 0xFE};

    assert(BitStrToOctetStr(bits2, strlen(bits2), out2, &mlen2) == 0);
    assert(mlen2 == 2);
    assert(memcmp(out2, expect2, mlen2) == 0);
    printf("Input bits : \"%s\" (blen=%zu)\n", bits2, strlen(bits2));
    print_hex("Output octets", out2, mlen2);

    const char *bits_bad = "10201";
    assert(BitStrToOctetStr(bits_bad, strlen(bits_bad), out2, &mlen2) == -1);
    printf("Invalid input \"%s\" rejected as expected (ret=-1).\n\n", bits_bad);
}

static void test_octetstr_to_bitstr(void)
{
    printf("=== [2] Test OctetStrToBitStr (GM/T 0009 6.2) ===\n");

    const uint8_t in1[] = {0x5A, 0xC3};
    char bits1[64];
    size_t blen1 = 0;
    const char *expect1 = "0101101011000011";

    assert(OctetStrToBitStr(in1, sizeof(in1), bits1, &blen1) == 0);
    assert(blen1 == 16);
    assert(strcmp(bits1, expect1) == 0);
    print_hex("Input octets ", in1, sizeof(in1));
    printf("Output bits  : \"%s\" (blen=%zu)\n", bits1, blen1);

    uint8_t rt_octets[8];
    size_t rt_mlen = 0;
    assert(BitStrToOctetStr(bits1, blen1, rt_octets, &rt_mlen) == 0);
    assert(rt_mlen == sizeof(in1));
    assert(memcmp(rt_octets, in1, sizeof(in1)) == 0);
    printf("Round-trip 6.2 -> 6.1 matched.\n\n");
}

static void test_int_to_octetstr(void)
{
    printf("=== [3] Test IntToOctetStr (GM/T 0009 6.3) ===\n");

    uint64_t x1 = 66051ULL; /* 0x010203 */
    uint8_t out1[4];
    const uint8_t expect1[] = {0x00, 0x01, 0x02, 0x03};

    assert(IntToOctetStr(x1, sizeof(out1), out1) == 0);
    assert(memcmp(out1, expect1, sizeof(out1)) == 0);
    printf("Input int  : %" PRIu64 " (mlen=4)\n", x1);
    print_hex("Output octets", out1, sizeof(out1));

    uint64_t x2 = 20241328ULL; /* student ID example */
    uint8_t out2[4];
    assert(IntToOctetStr(x2, sizeof(out2), out2) == 0);
    printf("Input int  : %" PRIu64 " (mlen=4)\n", x2);
    print_hex("Output octets", out2, sizeof(out2));

    uint8_t out32[32];
    assert(IntToOctetStr(1ULL, sizeof(out32), out32) == 0);
    for (size_t i = 0; i < 31; i++) {
        assert(out32[i] == 0x00);
    }
    assert(out32[31] == 0x01);
    printf("Input int  : 1 (mlen=32) -> 31 leading 0x00 bytes + 0x01 verified.\n");

    assert(IntToOctetStr(256ULL, 1, out1) == -1);
    printf("Overflow check (x=256, mlen=1) rejected as expected (ret=-1).\n\n");
}

static void test_octetstr_to_int(void)
{
    printf("=== [4] Test OctetStrToInt (GM/T 0009 6.4) ===\n");

    const uint8_t in1[] = {0x01, 0x23, 0x45};
    uint64_t x1 = 0;
    assert(OctetStrToInt(in1, sizeof(in1), &x1) == 0);
    assert(x1 == 74565ULL);
    print_hex("Input octets ", in1, sizeof(in1));
    printf("Output int   : %" PRIu64 " (0x%06" PRIX64 ")\n", x1, x1);

    uint8_t id_buf[4];
    uint64_t id_back = 0;
    assert(IntToOctetStr(20241328ULL, sizeof(id_buf), id_buf) == 0);
    assert(OctetStrToInt(id_buf, sizeof(id_buf), &id_back) == 0);
    assert(id_back == 20241328ULL);
    printf("Round-trip 6.3 <-> 6.4 for 20241328 matched.\n");

    uint8_t buf32[32] = {0};
    buf32[31] = 0x01;
    uint64_t val32 = 0;
    assert(OctetStrToInt(buf32, sizeof(buf32), &val32) == 0);
    assert(val32 == 1ULL);

    const uint8_t over9[9] = {0x01, 0, 0, 0, 0, 0, 0, 0, 0};
    assert(OctetStrToInt(over9, sizeof(over9), &val32) == -1);
    printf("9-byte uint64 overflow rejected as expected (ret=-1).\n\n");
}

static void test_key1_hsc32tu_sdf(uint8_t out_rand[8])
{
    printf("=== [5] Key 1 Hardware Test: HSC32TU VPN (096e:082e, SDF) ===\n");

    void *lib = dlopen("./libs/libhsctu_guomi_vpn.so", RTLD_NOW);
    assert(lib != NULL);

    fn_SDF_OpenDevice    pOpenDev  = (fn_SDF_OpenDevice)(uintptr_t)dlsym(lib, "SDF_OpenDevice");
    fn_SDF_CloseDevice   pCloseDev = (fn_SDF_CloseDevice)(uintptr_t)dlsym(lib, "SDF_CloseDevice");
    fn_SDF_OpenSession   pOpenSes  = (fn_SDF_OpenSession)(uintptr_t)dlsym(lib, "SDF_OpenSession");
    fn_SDF_CloseSession  pCloseSes = (fn_SDF_CloseSession)(uintptr_t)dlsym(lib, "SDF_CloseSession");
    fn_SDF_GetDeviceSN   pGetSN    = (fn_SDF_GetDeviceSN)(uintptr_t)dlsym(lib, "SDF_GetDeviceSN");
    fn_SDF_GenerateRandom pGenRand = (fn_SDF_GenerateRandom)(uintptr_t)dlsym(lib, "SDF_GenerateRandom");
    assert(pOpenDev && pCloseDev && pOpenSes && pCloseSes && pGetSN && pGenRand);

    V_SGD_HANDLE hDev = NULL;
    V_SGD_HANDLE hSes = NULL;
    assert(pOpenDev(&hDev) == 0);
    assert(pOpenSes(hDev, &hSes) == 0);
    printf("SDF_OpenDevice & SDF_OpenSession: OK (0x00000000)\n");

    V_SGD_UCHAR sn[64] = {0};
    V_SGD_UINT32 sn_len = sizeof(sn);
    assert(pGetSN(hSes, sn, &sn_len) == 0);
    printf("HSC32TU DeviceSN length: %u bytes (prefix: %.4s***)\n", sn_len, (const char *)sn);

    assert(pGenRand(hSes, out_rand, 8) == 0);
    verify_ukey_random_conversions("Key 1 (HSC32TU) 8-byte HW random", out_rand, 8);

    assert(pCloseSes(hSes) == 0);
    assert(pCloseDev(hDev) == 0);
    dlclose(lib);
}

static void test_key2_gm3000_skf(uint8_t out_rand[8])
{
    printf("=== [6] Key 2 Hardware Test: Longmai GM3000 (055c:db08, SKF) ===\n");

    void *lib = dlopen("./libs/libgm3000.1.0.so", RTLD_NOW);
    assert(lib != NULL);

    fn_SKF_EnumDev       pEnumDev   = (fn_SKF_EnumDev)(uintptr_t)dlsym(lib, "SKF_EnumDev");
    fn_SKF_ConnectDev    pConnDev   = (fn_SKF_ConnectDev)(uintptr_t)dlsym(lib, "SKF_ConnectDev");
    fn_SKF_DisConnectDev pDiscDev   = (fn_SKF_DisConnectDev)(uintptr_t)dlsym(lib, "SKF_DisConnectDev");
    fn_SKF_GetDevInfo    pGetInfo   = (fn_SKF_GetDevInfo)(uintptr_t)dlsym(lib, "SKF_GetDevInfo");
    fn_SKF_GenRandom     pGenRandom = (fn_SKF_GenRandom)(uintptr_t)dlsym(lib, "SKF_GenRandom");
    assert(pEnumDev && pConnDev && pDiscDev && pGetInfo && pGenRandom);

    char dev_names[256] = {0};
    uint32_t name_len = sizeof(dev_names);
    assert(pEnumDev(1, dev_names, &name_len) == 0);
    assert(strlen(dev_names) > 0);

    void *hDev = NULL;
    assert(pConnDev(dev_names, &hDev) == 0);

    SKF_DEVINFO info;
    memset(&info, 0, sizeof(info));
    assert(pGetInfo(hDev, &info) == 0);
    printf("GM3000 Manufacturer: %.64s, Label: %.32s, TotalSpace: %u\n",
           info.Manufacturer, info.Label, info.TotalSpace);

    assert(pGenRandom(hDev, out_rand, 8) == 0);
    verify_ukey_random_conversions("Key 2 (GM3000)  8-byte HW random", out_rand, 8);

    assert(pDiscDev(hDev) == 0);
    dlclose(lib);
}

int main(void)
{
    uint8_t rand_key1[8] = {0};
    uint8_t rand_key2[8] = {0};

    test_bitstr_to_octetstr();
    test_octetstr_to_bitstr();
    test_int_to_octetstr();
    test_octetstr_to_int();

    test_key1_hsc32tu_sdf(rand_key1);
    test_key2_gm3000_skf(rand_key2);

    assert(memcmp(rand_key1, rand_key2, 8) != 0);
    printf("Dual-UKey hardware random numbers verified distinct and all GM/T 0009 tests PASSED.\n");
    return 0;
}
