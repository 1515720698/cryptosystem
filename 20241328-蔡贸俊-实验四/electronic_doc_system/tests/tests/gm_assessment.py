"""Quantitative Commercial Cryptography Assessment for 'Application and Data Security' layer.

Follows 《商用密码应用安全性评估量化评估规则》(2023版) / GB/T 39786-2021 (Level 3),
calculating only the '应用和数据安全' (Application and Data Security, layer weight = 30/100) layer.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass


@dataclass
class IndicatorEval:
    name: str
    requirement_level: str  # "应" or "宜"
    weight: float
    applicable: bool
    d_effective: bool       # D: 密码使用有效性
    a_compliant: bool       # A: 密码算法/技术合规性 (SM2/SM3/SM4)
    k_key_security: bool    # K: 密钥管理及密码产品合规性 (软件模块 vs 商密认证硬件模块)
    unit_score: float       # 0.0, 0.25, 0.5, 1.0
    evidence: str


def dak_score(d: bool, a: bool, k: bool) -> float:
    """Standard 2023 rule D/A/K mapping for a single assessment object."""
    if not d:
        return 0.0
    if a and k:
        return 1.0
    if (a and not k) or (not a and k):
        return 0.5
    return 0.25


def build_current_assessment() -> list[IndicatorEval]:
    """Assess the currently implemented B/S Electronic Document System honestly."""
    items = [
        IndicatorEval(
            name="身份鉴别",
            requirement_level="应",
            weight=1.0,
            applicable=True,
            d_effective=False,  # 静态加盐SM3口令，缺少UKey/SM2挑战-应答动态鉴别因子，按严格三级密评判未达到强密码身份鉴别
            a_compliant=True,
            k_key_security=False,
            unit_score=0.0,
            evidence="数据库采用加盐 SM3 保存口令杂凑，满足黄金法则；但登录为单因子静态口令，尚未使用 UKey/SM2 挑战-应答动态鉴别。",
        ),
        IndicatorEval(
            name="访问控制信息完整性",
            requirement_level="宜",
            weight=0.4,
            applicable=True,
            d_effective=False,
            a_compliant=False,
            k_key_security=False,
            unit_score=0.0,
            evidence="已实现基于三员分立的 RBAC 访问控制，但数据库权限表记录尚未逐行附加 HMAC-SM3 完整性校验。",
        ),
        IndicatorEval(
            name="重要信息资源安全标记完整性",
            requirement_level="宜",
            weight=0.4,
            applicable=True,
            d_effective=False,
            a_compliant=False,
            k_key_security=False,
            unit_score=0.0,
            evidence="公文存在密级与缓急安全标记字段，目前尚未对安全标记字段单独做密码完整性保护。",
        ),
        IndicatorEval(
            name="重要数据传输机密性",
            requirement_level="应",
            weight=0.7,
            applicable=True,
            d_effective=True,
            a_compliant=True,
            k_key_security=False,  # 软件OpenSSL模块，非商密认证硬件密码设备
            unit_score=0.5,
            evidence="采用 SM2+SM4-CBC 数字信封加密公文正文并保护一次性会话密钥（注：本地为 HTTP+软件密码模块，未接入商密认证服务器密码机）。",
        ),
        IndicatorEval(
            name="重要数据存储机密性",
            requirement_level="应",
            weight=1.0,
            applicable=True,
            d_effective=True,
            a_compliant=True,
            k_key_security=False,
            unit_score=0.5,
            evidence="公文正文使用 SM4-CBC 加密存储，所有 SM2 私钥与 SM4 密钥均经 KEK+SM4-CBC+HMAC-SM3 封装，绝不明文落库。",
        ),
        IndicatorEval(
            name="重要数据传输完整性",
            requirement_level="应",
            weight=0.7,
            applicable=True,
            d_effective=True,
            a_compliant=True,
            k_key_security=False,
            unit_score=0.5,
            evidence="传输信封附加 HMAC-SM3、原文 SM3 摘要与发送方 SM2 数字签名，接收方先验签再解密。",
        ),
        IndicatorEval(
            name="重要数据存储完整性",
            requirement_level="应",
            weight=0.7,
            applicable=True,
            d_effective=True,
            a_compliant=True,
            k_key_security=False,
            unit_score=0.5,
            evidence="存储公文附加 HMAC-SM3 与 SM3 原文摘要；安全审计日志采用 SM3 链式杂凑防篡改；密钥密文使用 HMAC-SM3 认证。",
        ),
        IndicatorEval(
            name="不可否认性",
            requirement_level="应",
            weight=0.7,
            applicable=True,
            d_effective=True,
            a_compliant=True,
            k_key_security=False,
            unit_score=0.5,
            evidence="公文审核（review_sig）、发送数字信封（signature）与收文签收回执（receipt_sig）均采用 SM2+SM3 数字签名实现抗抵赖。",
        ),
    ]
    return items


def calculate_layer_score(items: list[IndicatorEval], layer_weight: float = 30.0) -> dict:
    applicable = [x for x in items if x.applicable]
    total_w = sum(x.weight for x in applicable)
    weighted_sum = sum(x.unit_score * x.weight for x in applicable)
    normalized_100 = (weighted_sum / total_w) * 100.0 if total_w > 0 else 0.0
    contribution_30 = (normalized_100 / 100.0) * layer_weight
    return {
        "total_applicable_weight": round(total_w, 2),
        "weighted_score_sum": round(weighted_sum, 4),
        "layer_normalized_100": round(normalized_100, 2),
        "layer_contribution_of_30": round(contribution_30, 2),
        "items": [asdict(x) for x in items],
    }


def main() -> None:
    current = build_current_assessment()
    res = calculate_layer_score(current)
    print("=== 《商用密码应用安全性评估量化评估规则》——应用和数据安全层面计算结果 ===")
    for item in current:
        print(
            f"- {item.name:14s} | 约束:{item.requirement_level} | 权重:{item.weight:.1f} | "
            f"D={int(item.d_effective)} A={int(item.a_compliant)} K={int(item.k_key_security)} | "
            f"单元得分:{item.unit_score:.2f}"
        )
    print(f"\n适用指标总权重 Σw = {res['total_applicable_weight']}")
    print(f"加权得分和 Σ(s_i * w_i) = {res['weighted_score_sum']}")
    print(f"应用和数据安全层面折算百分制得分 = {res['layer_normalized_100']} / 100")
    print(f"按层面权重 30% 折算对全系统贡献分 = {res['layer_contribution_of_30']} / 30")
    print("\n说明：若将软件密码模块替换为通过商用密码产品认证的智能密码钥匙(UKey)+服务器密码机(K=1)，")
    print("并补充 SM2 挑战-应答身份鉴别及访问控制/安全标记 HMAC-SM3 完整性保护，该层面得分可提升至 100.00 / 100（贡献 30.00 / 30）。")


if __name__ == "__main__":
    main()
