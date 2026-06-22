"""
AI比价引擎 - 多模型级联回退
使用6个NVIDIA模型 + DeepSeek作为最终稳定回退
"""
import json
import time
import requests
from openai import OpenAI
from typing import Optional

# ===================== 模型配置 =====================

# NVIDIA 托管的模型（通过 OpenAI 兼容接口）
NVIDIA_MODELS = [
    {
        "name": "deepseek-ai/deepseek-v4-flash",
        "api_key": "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",
        "base_url": "https://integrate.api.nvidia.com/v1",
        "priority": 1,
        "config": {
            "temperature": 0.1,
            "top_p": 0.95,
            "max_tokens": 16384,
            "extra_body": {"chat_template_kwargs": {"thinking": False}},
        }
    },
    {
        "name": "deepseek-ai/deepseek-v4-pro",
        "api_key": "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",
        "base_url": "https://integrate.api.nvidia.com/v1",
        "priority": 2,
        "config": {
            "temperature": 0.1,
            "top_p": 0.95,
            "max_tokens": 16384,
            "extra_body": {"chat_template_kwargs": {"thinking": False}},
        }
    },
    {
        "name": "mistralai/mistral-small-4-119b-2603",
        "api_key": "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",
        "base_url": "https://integrate.api.nvidia.com/v1",
        "priority": 3,
        "config": {
            "temperature": 0.1,
            "top_p": 1.00,
            "max_tokens": 16384,
        }
    },
    {
        "name": "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",
        "api_key": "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",
        "base_url": "https://integrate.api.nvidia.com/v1",
        "priority": 4,
        "config": {
            "temperature": 0.1,
            "top_p": 0.95,
            "max_tokens": 65536,
            "extra_body": {"chat_template_kwargs": {"enable_thinking": False}},
        }
    },
    {
        "name": "moonshotai/kimi-k2.6",
        "api_key": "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",
        "base_url": "https://integrate.api.nvidia.com/v1",
        "priority": 5,
        "config": {
            "temperature": 0.1,
            "top_p": 1.00,
            "max_tokens": 16384,
        }
    },
    {
        "name": "minimaxai/minimax-m3",
        "api_key": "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",
        "base_url": "https://integrate.api.nvidia.com/v1",
        "priority": 6,
        "config": {
            "temperature": 0.1,
            "top_p": 0.95,
            "max_tokens": 8192,
        }
    },
]

# DeepSeek 直连（最终稳定回退）
DEEPSEEK_CONFIG = {
    "api_key": "sk-06ada1e9a7054403bb369ef15e9df62c",
    "base_url": "https://api.deepseek.com",
    "model": "deepseek-chat",
    "config": {
        "temperature": 0.1,
        "max_tokens": 8192,
    }
}


# ===================== 调用函数 =====================

def call_nvidia_model(model_cfg: dict, messages: list) -> Optional[str]:
    """调用 NVIDIA 托管的模型"""
    try:
        client = OpenAI(
            base_url=model_cfg["base_url"],
            api_key=model_cfg["api_key"],
            timeout=60,
        )
        kwargs = {
            "model": model_cfg["name"],
            "messages": messages,
            **model_cfg["config"],
            "stream": False,
        }
        completion = client.chat.completions.create(**kwargs)
        return completion.choices[0].message.content
    except Exception as e:
        print(f"  [NVIDIA {model_cfg['name']}] 失败: {e}")
        return None


def call_deepseek(messages: list) -> Optional[str]:
    """调用 DeepSeek 直连（最终回退）"""
    try:
        payload = {
            "model": DEEPSEEK_CONFIG["model"],
            "messages": messages,
            **DEEPSEEK_CONFIG["config"],
            "stream": False,
        }
        headers = {
            "Authorization": f"Bearer {DEEPSEEK_CONFIG['api_key']}",
            "Content-Type": "application/json",
        }
        resp = requests.post(
            f"{DEEPSEEK_CONFIG['base_url']}/chat/completions",
            headers=headers,
            json=payload,
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"]
    except Exception as e:
        print(f"  [DeepSeek] 失败: {e}")
        return None


def ai_compare(prompt: str, product_data: dict) -> dict:
    """
    核心比价函数 - 多模型级联回退

    参数:
        prompt: 系统提示词
        product_data: 商品数据 dict

    返回:
        {
            "success": True/False,
            "result": "AI分析结果文本",
            "model_used": "使用的模型名称",
            "fallback_chain": ["模型1", "模型2", ...]
        }
    """
    # 构建 messages
    system_msg = {
        "role": "system",
        "content": prompt
    }
    user_msg = {
        "role": "user",
        "content": json.dumps(product_data, ensure_ascii=False, indent=2)
    }
    messages = [system_msg, user_msg]

    fallback_chain = []
    result = None
    model_used = None

    # 1. 尝试 NVIDIA 模型（按优先级）
    for model_cfg in sorted(NVIDIA_MODELS, key=lambda x: x["priority"]):
        fallback_chain.append(f"NVIDIA-{model_cfg['name']}")
        print(f"  🔄 尝试模型: NVIDIA {model_cfg['name']}...")
        result = call_nvidia_model(model_cfg, messages)
        if result:
            model_used = f"NVIDIA-{model_cfg['name']}"
            print(f"  ✅ 成功: {model_used}")
            break
        else:
            print(f"  ❌ 失败，回退下一个模型...")

    # 2. 如果所有 NVIDIA 模型都失败，用 DeepSeek
    if not result:
        fallback_chain.append("DeepSeek")
        print(f"  🔄 尝试最终回退: DeepSeek...")
        result = call_deepseek(messages)
        if result:
            model_used = "DeepSeek"
            print(f"  ✅ 成功: DeepSeek")
        else:
            print(f"  ❌ 所有模型都失败")

    return {
        "success": result is not None,
        "result": result or "所有AI模型均无法响应",
        "model_used": model_used or "none",
        "fallback_chain": fallback_chain,
    }


def ai_compare_simple(prompt: str, product_text: str) -> dict:
    """简化版 - 直接传文本数据"""
    system_msg = {"role": "system", "content": prompt}
    user_msg = {"role": "user", "content": product_text}
    messages = [system_msg, user_msg]

    fallback_chain = []
    result = None
    model_used = None

    for model_cfg in sorted(NVIDIA_MODELS, key=lambda x: x["priority"]):
        fallback_chain.append(f"NVIDIA-{model_cfg['name']}")
        print(f"  🔄 尝试模型: NVIDIA {model_cfg['name']}...")
        result = call_nvidia_model(model_cfg, messages)
        if result:
            model_used = f"NVIDIA-{model_cfg['name']}"
            print(f"  ✅ 成功: {model_used}")
            break

    if not result:
        fallback_chain.append("DeepSeek")
        print(f"  🔄 尝试最终回退: DeepSeek...")
        result = call_deepseek(messages)
        if result:
            model_used = "DeepSeek"
            print(f"  ✅ 成功: DeepSeek")

    return {
        "success": result is not None,
        "result": result or "所有AI模型均无法响应",
        "model_used": model_used or "none",
        "fallback_chain": fallback_chain,
    }
