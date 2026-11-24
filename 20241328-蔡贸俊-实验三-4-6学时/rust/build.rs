fn main() {
    // 告知 cargo 链接根目录下的 C 静态库或动态库，以及系统安装的 GmSSL 库
    println!("cargo:rustc-link-search=native=../build");
    println!("cargo:rustc-link-search=native=/usr/local/lib");
    println!("cargo:rustc-link-lib=gmssl");
    println!("cargo:rerun-if-changed=../include/lab.h");
    println!("cargo:rerun-if-changed=src/ffi.rs");
}
