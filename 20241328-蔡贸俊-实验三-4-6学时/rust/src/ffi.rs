//! C 语言底层的 FFI 原语绑定 (对应 include/lab.h)

use std::os::raw::{c_int, c_uint};

pub const LAB_OK: c_int = 0;
pub const LAB_ARG: c_int = -1;
pub const LAB_BUFFER: c_int = -2;
pub const LAB_CRYPTO: c_int = -3;
pub const LAB_NO_KEY: c_int = -4;
pub const LAB_EXISTS: c_int = -5;
pub const LAB_VERIFY: c_int = -6;

pub const LAB_SM3_SIZE: usize = 32;
pub const LAB_KEY_SLOTS: usize = 4;
pub const LAB_SM4_KEY_SIZE: usize = 16;
pub const LAB_SM4_IV_SIZE: usize = 16;
pub const LAB_SM4_MAX_INPUT: usize = 4096;
pub const LAB_SM2_PUBLIC_MAX: usize = 256;
pub const LAB_SM2_SIG_MAX: usize = 72;
pub const LAB_SM2_PLAIN_MAX: usize = 255;
pub const LAB_SM2_CIPHER_MAX: usize = 366;

#[repr(C)]
pub struct LabSessionOpaque {
    _private: [u8; 0],
}

pub type LabSessionPtr = *mut LabSessionOpaque;

extern "C" {
    pub fn lab_open() -> LabSessionPtr;
    pub fn lab_close(s: LabSessionPtr);
    pub fn lab_random(s: LabSessionPtr, out: *mut u8, len: usize) -> c_int;

    pub fn lab_sm2_generate(s: LabSessionPtr, slot: c_uint) -> c_int;
    pub fn lab_sm2_export_public(
        s: LabSessionPtr,
        slot: c_uint,
        out: *mut u8,
        cap: usize,
        len: *mut usize,
    ) -> c_int;
    pub fn lab_sm2_destroy(s: LabSessionPtr, slot: c_uint) -> c_int;

    pub fn lab_sm2_sign(
        s: LabSessionPtr,
        slot: c_uint,
        msg: *const u8,
        n: usize,
        sig: *mut u8,
        cap: usize,
        siglen: *mut usize,
    ) -> c_int;
    pub fn lab_sm2_verify(
        der: *const u8,
        derlen: usize,
        msg: *const u8,
        n: usize,
        sig: *const u8,
        siglen: usize,
    ) -> c_int;
    pub fn lab_sm2_encrypt(
        der: *const u8,
        derlen: usize,
        input: *const u8,
        n: usize,
        out: *mut u8,
        cap: usize,
        len: *mut usize,
    ) -> c_int;
    pub fn lab_sm2_decrypt(
        s: LabSessionPtr,
        slot: c_uint,
        input: *const u8,
        n: usize,
        out: *mut u8,
        cap: usize,
        len: *mut usize,
    ) -> c_int;

    pub fn lab_sm4_generate(s: LabSessionPtr, slot: c_uint) -> c_int;
    pub fn lab_sm4_import(s: LabSessionPtr, slot: c_uint, key: *const u8, len: usize) -> c_int;
    pub fn lab_sm4_destroy(s: LabSessionPtr, slot: c_uint) -> c_int;

    pub fn lab_sm4_encrypt(
        s: LabSessionPtr,
        slot: c_uint,
        iv: *const u8,
        input: *const u8,
        n: usize,
        out: *mut u8,
        cap: usize,
        len: *mut usize,
    ) -> c_int;
    pub fn lab_sm4_decrypt(
        s: LabSessionPtr,
        slot: c_uint,
        iv: *const u8,
        input: *const u8,
        n: usize,
        out: *mut u8,
        cap: usize,
        len: *mut usize,
    ) -> c_int;

    pub fn lab_sm3(input: *const u8, len: usize, out: *mut u8, cap: usize) -> c_int;
}
