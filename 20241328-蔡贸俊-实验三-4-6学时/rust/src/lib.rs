//! # 密码系统设计实验三（4-6学时）Rust 密码服务与密钥管理安全接口
//!
//! **作者：** 蔡贸俊 (学号 20241328)  
//! **班级：** 2413  
//! **设计原则：**
//! 1. **RAII 与内存安全：** Session 结构体实现 `Drop` 特征，退出生命周期时自动调用 `lab_close` 安全清零并释放内存；
//! 2. **类型安全与边界检查：** 将 C 返回码转换为 Rust 强类型 `Result<T, CryptoError>`；
//! 3. **防重入与槽位隔离：** 槽位必须在 1..=4 之间，严禁越界访问。

pub mod ffi;

use std::fmt;

#[derive(Debug, PartialEq, Eq, Clone, Copy)]
pub enum CryptoError {
    InvalidArgument,
    BufferTooSmall,
    CryptoOperationFailed,
    KeyNotFound,
    KeyAlreadyExists,
    VerifyFailed,
    SessionClosed,
    Unknown(i32),
}

impl fmt::Display for CryptoError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            CryptoError::InvalidArgument => write!(f, "参数无效 (LAB_ARG)"),
            CryptoError::BufferTooSmall => write!(f, "输出缓冲区容量不足 (LAB_BUFFER)"),
            CryptoError::CryptoOperationFailed => write!(f, "底层密码运算失败 (LAB_CRYPTO)"),
            CryptoError::KeyNotFound => write!(f, "密钥槽位为空 (LAB_NO_KEY)"),
            CryptoError::KeyAlreadyExists => write!(f, "密钥槽位已被占用 (LAB_EXISTS)"),
            CryptoError::VerifyFailed => write!(f, "签名验签或完整性校验失败 (LAB_VERIFY)"),
            CryptoError::SessionClosed => write!(f, "会话句柄不可用 (LAB_SESSION_CLOSED)"),
            CryptoError::Unknown(c) => write!(f, "未知密码错误码: {c}"),
        }
    }
}

impl std::error::Error for CryptoError {}

impl From<i32> for CryptoError {
    fn from(code: i32) -> Self {
        match code {
            ffi::LAB_ARG => CryptoError::InvalidArgument,
            ffi::LAB_BUFFER => CryptoError::BufferTooSmall,
            ffi::LAB_CRYPTO => CryptoError::CryptoOperationFailed,
            ffi::LAB_NO_KEY => CryptoError::KeyNotFound,
            ffi::LAB_EXISTS => CryptoError::KeyAlreadyExists,
            ffi::LAB_VERIFY => CryptoError::VerifyFailed,
            c => CryptoError::Unknown(c),
        }
    }
}

pub type Result<T> = std::result::Result<T, CryptoError>;

/// 密码会话包装器（遵循 RAII）
pub struct CryptoSession {
    handle: ffi::LabSessionPtr,
}

impl CryptoSession {
    /// 打开一个新的隔离会话，初始化 4 个独立 SM2/SM4 密钥槽
    pub fn open() -> Result<Self> {
        let ptr = unsafe { ffi::lab_open() };
        if ptr.is_null() {
            Err(CryptoError::CryptoOperationFailed)
        } else {
            Ok(Self { handle: ptr })
        }
    }

    /// 生成密码学安全伪随机数
    pub fn random_bytes(&self, count: usize) -> Result<Vec<u8>> {
        let mut buf = vec![0u8; count];
        let rc = unsafe { ffi::lab_random(self.handle, buf.as_mut_ptr(), count) };
        if rc == ffi::LAB_OK {
            Ok(buf)
        } else {
            Err(CryptoError::from(rc))
        }
    }

    fn check_slot(slot: u32) -> Result<()> {
        if (1..=ffi::LAB_KEY_SLOTS as u32).contains(&slot) {
            Ok(())
        } else {
            Err(CryptoError::InvalidArgument)
        }
    }

    // --- SM2 密钥管理与密码运算 ---

    /// 在指定槽位生成 SM2 密钥对
    pub fn sm2_generate_key(&mut self, slot: u32) -> Result<()> {
        Self::check_slot(slot)?;
        let rc = unsafe { ffi::lab_sm2_generate(self.handle, slot) };
        if rc == ffi::LAB_OK { Ok(()) } else { Err(CryptoError::from(rc)) }
    }

    /// 导出指定槽位的 SM2 公钥（SPKI DER 格式）
    pub fn sm2_export_public_key(&self, slot: u32) -> Result<Vec<u8>> {
        Self::check_slot(slot)?;
        let mut out = vec![0u8; ffi::LAB_SM2_PUBLIC_MAX];
        let mut out_len = 0usize;
        let rc = unsafe {
            ffi::lab_sm2_export_public(
                self.handle,
                slot,
                out.as_mut_ptr(),
                out.len(),
                &mut out_len as *mut usize,
            )
        };
        if rc == ffi::LAB_OK {
            out.truncate(out_len);
            Ok(out)
        } else {
            Err(CryptoError::from(rc))
        }
    }

    /// 销毁并清零指定槽位的 SM2 密钥
    pub fn sm2_destroy_key(&mut self, slot: u32) -> Result<()> {
        Self::check_slot(slot)?;
        let rc = unsafe { ffi::lab_sm2_destroy(self.handle, slot) };
        if rc == ffi::LAB_OK { Ok(()) } else { Err(CryptoError::from(rc)) }
    }

    /// 使用槽位内的 SM2 私钥对消息签名
    pub fn sm2_sign(&self, slot: u32, message: &[u8]) -> Result<Vec<u8>> {
        Self::check_slot(slot)?;
        let mut sig = vec![0u8; ffi::LAB_SM2_SIG_MAX];
        let mut sig_len = 0usize;
        let rc = unsafe {
            ffi::lab_sm2_sign(
                self.handle,
                slot,
                message.as_ptr(),
                message.len(),
                sig.as_mut_ptr(),
                sig.len(),
                &mut sig_len as *mut usize,
            )
        };
        if rc == ffi::LAB_OK {
            sig.truncate(sig_len);
            Ok(sig)
        } else {
            Err(CryptoError::from(rc))
        }
    }

    /// 使用槽位内的 SM2 私钥解密密文
    pub fn sm2_decrypt(&self, slot: u32, ciphertext: &[u8]) -> Result<Vec<u8>> {
        Self::check_slot(slot)?;
        let mut plain = vec![0u8; ffi::LAB_SM2_PLAIN_MAX];
        let mut plain_len = 0usize;
        let rc = unsafe {
            ffi::lab_sm2_decrypt(
                self.handle,
                slot,
                ciphertext.as_ptr(),
                ciphertext.len(),
                plain.as_mut_ptr(),
                plain.len(),
                &mut plain_len as *mut usize,
            )
        };
        if rc == ffi::LAB_OK {
            plain.truncate(plain_len);
            Ok(plain)
        } else {
            Err(CryptoError::from(rc))
        }
    }

    // --- SM4 密钥管理与密码运算 ---

    /// 在指定槽位生成 SM4 随机密钥
    pub fn sm4_generate_key(&mut self, slot: u32) -> Result<()> {
        Self::check_slot(slot)?;
        let rc = unsafe { ffi::lab_sm4_generate(self.handle, slot) };
        if rc == ffi::LAB_OK { Ok(()) } else { Err(CryptoError::from(rc)) }
    }

    /// 向指定槽位导入已知的 16 字节 SM4 测试密钥
    pub fn sm4_import_key(&mut self, slot: u32, key: &[u8]) -> Result<()> {
        Self::check_slot(slot)?;
        if key.len() != ffi::LAB_SM4_KEY_SIZE {
            return Err(CryptoError::InvalidArgument);
        }
        let rc = unsafe {
            ffi::lab_sm4_import(self.handle, slot, key.as_ptr(), key.len())
        };
        if rc == ffi::LAB_OK { Ok(()) } else { Err(CryptoError::from(rc)) }
    }

    /// 销毁并清零指定槽位的 SM4 密钥
    pub fn sm4_destroy_key(&mut self, slot: u32) -> Result<()> {
        Self::check_slot(slot)?;
        let rc = unsafe { ffi::lab_sm4_destroy(self.handle, slot) };
        if rc == ffi::LAB_OK { Ok(()) } else { Err(CryptoError::from(rc)) }
    }

    /// 使用槽位内 SM4 密钥执行 CBC 加密（PKCS#7 自动填充）
    pub fn sm4_encrypt(&self, slot: u32, iv: &[u8; 16], plaintext: &[u8]) -> Result<Vec<u8>> {
        Self::check_slot(slot)?;
        if plaintext.len() > ffi::LAB_SM4_MAX_INPUT {
            return Err(CryptoError::InvalidArgument);
        }
        let max_out = plaintext.len() + ffi::LAB_SM4_KEY_SIZE;
        let mut cipher = vec![0u8; max_out];
        let mut cipher_len = 0usize;
        let rc = unsafe {
            ffi::lab_sm4_encrypt(
                self.handle,
                slot,
                iv.as_ptr(),
                plaintext.as_ptr(),
                plaintext.len(),
                cipher.as_mut_ptr(),
                cipher.len(),
                &mut cipher_len as *mut usize,
            )
        };
        if rc == ffi::LAB_OK {
            cipher.truncate(cipher_len);
            Ok(cipher)
        } else {
            Err(CryptoError::from(rc))
        }
    }

    /// 使用槽位内 SM4 密钥执行 CBC 解密（自动剥除 PKCS#7 填充）
    pub fn sm4_decrypt(&self, slot: u32, iv: &[u8; 16], ciphertext: &[u8]) -> Result<Vec<u8>> {
        Self::check_slot(slot)?;
        let mut plain = vec![0u8; ciphertext.len()];
        let mut plain_len = 0usize;
        let rc = unsafe {
            ffi::lab_sm4_decrypt(
                self.handle,
                slot,
                iv.as_ptr(),
                ciphertext.as_ptr(),
                ciphertext.len(),
                plain.as_mut_ptr(),
                plain.len(),
                &mut plain_len as *mut usize,
            )
        };
        if rc == ffi::LAB_OK {
            plain.truncate(plain_len);
            Ok(plain)
        } else {
            Err(CryptoError::from(rc))
        }
    }
}

impl Drop for CryptoSession {
    fn drop(&mut self) {
        if !self.handle.is_null() {
            unsafe {
                ffi::lab_close(self.handle);
            }
            self.handle = std::ptr::null_mut();
        }
    }
}

// --- 无状态公开接口（仅依赖公钥/输入） ---

/// 使用 SM2 公钥 DER 验证签名
pub fn sm2_verify(public_key_der: &[u8], message: &[u8], signature: &[u8]) -> Result<()> {
    let rc = unsafe {
        ffi::lab_sm2_verify(
            public_key_der.as_ptr(),
            public_key_der.len(),
            message.as_ptr(),
            message.len(),
            signature.as_ptr(),
            signature.len(),
        )
    };
    if rc == ffi::LAB_OK {
        Ok(())
    } else {
        Err(CryptoError::VerifyFailed)
    }
}

/// 使用 SM2 公钥 DER 加密明文（1..=255字节）
pub fn sm2_encrypt(public_key_der: &[u8], plaintext: &[u8]) -> Result<Vec<u8>> {
    let mut out = vec![0u8; ffi::LAB_SM2_CIPHER_MAX];
    let mut out_len = 0usize;
    let rc = unsafe {
        ffi::lab_sm2_encrypt(
            public_key_der.as_ptr(),
            public_key_der.len(),
            plaintext.as_ptr(),
            plaintext.len(),
            out.as_mut_ptr(),
            out.len(),
            &mut out_len as *mut usize,
        )
    };
    if rc == ffi::LAB_OK {
        out.truncate(out_len);
        Ok(out)
    } else {
        Err(CryptoError::from(rc))
    }
}

/// 计算 SM3 哈希值（输出 32 字节摘要）
pub fn sm3_hash(input: &[u8]) -> Result<[u8; 32]> {
    let mut out = [0u8; 32];
    let rc = unsafe {
        ffi::lab_sm3(
            if input.is_empty() { std::ptr::null() } else { input.as_ptr() },
            input.len(),
            out.as_mut_ptr(),
            out.len(),
        )
    };
    if rc == ffi::LAB_OK {
        Ok(out)
    } else {
        Err(CryptoError::from(rc))
    }
}
