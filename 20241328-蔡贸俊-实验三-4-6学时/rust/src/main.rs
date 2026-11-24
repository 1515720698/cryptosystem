//! Rust 实验三（4-6学时）选做项：全面测试与验证程序
//! 运行模式：cargo run --bin verify_rust

use lab_crypto::{sm2_encrypt, sm2_verify, sm3_hash, CryptoError, CryptoSession};

fn hex_str(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{:02x}", b)).collect()
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    println!("============================================================");
    println!("《密码系统设计》实验三（4-6学时）Rust 选做项验证程序");
    println!("姓名：蔡贸俊  学号：20241328  班级：2413");
    println!("============================================================");

    // 1. 初始化密码会话
    println!("\n[1] 初始化安全密码会话 (RAII 测试)...");
    let mut session = CryptoSession::open()?;
    println!("  -> 会话创建成功，已分配独立 4-slot SM2/SM4 隔离环境。");

    // 2. SM3 哈希算法验证 (Known Answer Test)
    println!("\n[2] SM3 摘要计算验证...");
    let sm3_abc = sm3_hash(b"abc")?;
    let sm3_abc_hex = hex_str(&sm3_abc);
    println!("  -> SM3(\"abc\") = {}", sm3_abc_hex);
    assert_eq!(
        sm3_abc_hex,
        "66c7f0f462eeedd9d1f2d46bdc10e4e24167c4875cf2f7a2297da02b8f4ba8e0",
        "SM3 标准向量比对不一致！"
    );
    let sm3_empty = sm3_hash(b"")?;
    assert_eq!(
        hex_str(&sm3_empty),
        "1ab21d8355cfa17f8e61194831e81a8f22bec8c728fefb747ed035eb5082aa2b",
        "SM3 空输入标准向量比对不一致！"
    );
    println!("  -> SM3 标准向量与空输入测试全部通过！");

    // 3. SM2 密钥生成、导出、签名验签与加解密
    println!("\n[3] SM2 密钥管理与算法验证...");
    session.sm2_generate_key(1)?;
    println!("  -> 槽位 1 成功生成 SM2 密钥对。");

    // 重复写入槽位应当被拒绝
    assert_eq!(session.sm2_generate_key(1), Err(CryptoError::KeyAlreadyExists));
    println!("  -> 防覆盖验证通过：重复在已占用槽位写入被正确拦截。");

    // 导出公钥
    let pub_key_der = session.sm2_export_public_key(1)?;
    println!("  -> 导出 SPKI DER 格式公钥成功，长度: {} 字节。", pub_key_der.len());

    // 签名与验签
    let msg = b"20241328-CaiMaojun-CryptoLab3";
    let sig = session.sm2_sign(1, msg)?;
    println!("  -> SM2 签名生成成功，签名长度: {} 字节。", sig.len());
    sm2_verify(&pub_key_der, msg, &sig)?;
    println!("  -> 正向验签成功！");

    // 篡改验签失败测试
    let tampered_msg = b"20241328-CaiMaojun-CryptoLab3-Tampered";
    assert_eq!(sm2_verify(&pub_key_der, tampered_msg, &sig), Err(CryptoError::VerifyFailed));
    println!("  -> 负例安全测试通过：篡改消息后验签被正确拒绝。");

    // 加密与解密
    let plaintext = b"Hello openEuler Rust SM2!";
    let ciphertext = sm2_encrypt(&pub_key_der, plaintext)?;
    println!("  -> SM2 公钥加密成功，密文长度: {} 字节。", ciphertext.len());
    let decrypted = session.sm2_decrypt(1, &ciphertext)?;
    assert_eq!(decrypted, plaintext, "SM2 解密结果与原明文不一致！");
    println!("  -> SM2 私钥解密一致性验证通过！");

    // 4. SM4 密钥导入、CBC 加解密与 PKCS#7 验证
    println!("\n[4] SM4 密钥管理与 CBC 加解密验证...");
    let test_key: [u8; 16] = [
        0x01, 0x23, 0x45, 0x67, 0x89, 0xab, 0xcd, 0xef,
        0xfe, 0xdc, 0xba, 0x98, 0x76, 0x54, 0x32, 0x10,
    ];
    let iv: [u8; 16] = [
        0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07,
        0x08, 0x09, 0x0a, 0x0b, 0x0c, 0x0d, 0x0e, 0x0f,
    ];
    session.sm4_import_key(1, &test_key)?;
    println!("  -> 槽位 1 成功导入标准测试密钥。");

    let sm4_plain = b"abc";
    let sm4_cipher = session.sm4_encrypt(1, &iv, sm4_plain)?;
    let sm4_cipher_hex = hex_str(&sm4_cipher);
    println!("  -> SM4-CBC(\"abc\") = {}", sm4_cipher_hex);
    assert_eq!(
        sm4_cipher_hex,
        "4301693c448c7da7cff13f84690f7dea",
        "SM4-CBC 标准向量与 OpenSSL 交叉测试不一致！"
    );
    let sm4_decrypted = session.sm4_decrypt(1, &iv, &sm4_cipher)?;
    assert_eq!(sm4_decrypted, sm4_plain, "SM4 解密不一致！");
    println!("  -> SM4-CBC 加密结果与 OpenSSL 交叉验证完全一致，解密还原成功！");

    // 5. 密钥安全销毁与槽位复用
    println!("\n[5] 密钥安全销毁与槽位复用验证...");
    session.sm4_destroy_key(1)?;
    assert_eq!(session.sm4_encrypt(1, &iv, sm4_plain), Err(CryptoError::KeyNotFound));
    println!("  -> 销毁后调用加密被正确拦截 (KeyNotFound)。");
    session.sm4_generate_key(1)?;
    println!("  -> 销毁后槽位成功重新生成并复用！");

    println!("\n============================================================");
    println!("🎉 全部 Rust 选做项密码算法接口与密钥管理测试 100% 通过！");
    println!("============================================================");
    Ok(())
}
