"""应用配置。"""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "rag-studio"
    app_version: str = "0.1.0"
    env: str = "local"
    log_level: str = "INFO"
    api_prefix: str = "/api"
    cors_origins: str = "http://localhost:7200"

    database_url: str = "postgresql+asyncpg://rag:rag@localhost:7210/rag"
    redis_url: str = "redis://localhost:7211/0"

    upload_dir: str = "./data/uploads"
    # 单文件上限（含 zip 压缩包本身）；文件夹/批量上传不按总量截断
    max_upload_mb: int = 1024
    # zip 解压后的总大小与条目数保护（防 zip bomb）
    max_archive_mb: int = 4096
    max_archive_entries: int = 2000
    max_batch_files: int = 200

    llm_provider: str = "ollama"
    llm_base_url: str = "https://ollama.com"
    llm_model: str = "deepseek-v4.1-flash:1017"
    llm_api_key: str = ""

    # --- 检索增强（R366）---
    query_rewrite_model: str = ""  # 空 = 复用 llm_model
    query_rewrite_timeout_s: float = 12.0
    query_rewrite_cache_size: int = 256
    # Agent 默认检索策略（rewrite + 多查询 + 拒答阈值）
    agent_rewrite: bool = True
    agent_multi_query: bool = True
    agent_min_score: float = 0.08
    # 融合：按引擎质量加权；向量/关键词权重可通过 ENGINE_WEIGHTS JSON 覆盖
    engine_weights: dict[str, float] = Field(
        default_factory=lambda: {
            "pg_bm25": 1.0,
            "pg_vector": 1.15,
            "es_bm25": 1.05,
            "sag2": 1.0,
            "pageindex": 0.95,
            "graphrag": 0.9,
        }
    )
    vector_sim_floor: float = 0.55
    vector_sim_full: float = 0.85
    # min_score 相对校准：effective = max(请求值, top_score * relative_floor)
    retrieval_relative_min_score: float = 0.35
    # 上下文组装
    context_max_items: int = 8
    context_token_budget: int = 2400
    context_max_per_document: int = 2
    context_merge_adjacent: bool = True
    context_expand_parent: bool = True
    # 多引擎并发与结果缓存
    retrieval_concurrency: int = 4
    retrieval_cache_ttl_s: float = 30.0
    retrieval_cache_size: int = 128
    # 评测答案侧
    eval_answer_mode: str = "extractive"  # extractive | llm
    # 精排（Rerank）：local=fastembed cross-encoder / api=远端 /rerank / none=关闭
    agent_rerank: bool = True
    rerank_provider: str = "local"
    rerank_model: str = "BAAI/bge-reranker-v2-m3-int8"
    rerank_api_url: str = ""
    rerank_api_key: str = ""
    rerank_timeout_s: float = 10.0
    rerank_max_candidates: int = 24
    rerank_max_doc_chars: int = 1200
    # 多轮指代消解时带入的历史消息条数（最近 N 条 user/assistant）
    query_rewrite_history_messages: int = 6
    query_rewrite_history_chars: int = 300

    # --- 观测 / 成本（R370）：每百万 token 单价（USD）---
    model_input_price_per_mtok: float = 0.27
    model_output_price_per_mtok: float = 1.10

    # --- Agent 生产化（R367）：API Key / 配额 / 记忆 ---
    agent_api_key_prefix: str = "rg_"
    agent_api_key_bytes: int = 32
    agent_default_monthly_quota_tokens: int = 0  # 0 = 不限
    agent_default_memory_window: int = 8
    agent_max_memory_window: int = 50
    agent_max_citations: int = 5

    embedding_provider: str = "fastembed"
    embedding_model: str = "BAAI/bge-small-zh-v1.5"
    embedding_dim: int = 512

    es_enabled: bool = False
    es_url: str = "http://localhost:7212"
    es_index_prefix: str = "ragstudio"

    minio_enabled: bool = False

    # --- Build Agent（R373/R374）：OpenCode sidecar ---
    build_agent_enabled: bool = True
    build_agent_url: str = "http://127.0.0.1:7202"
    build_agent_token: str = ""
    build_agent_model: str = ""  # 空 = sidecar 默认模型
    build_agent_timeout_s: float = 900.0
    build_agent_workspace_root: str = "./data/build-workspaces"
    build_assets_dir: str = "./build-assets"
    # 破坏性动作（发布 Agent / 生成 Key）必须显式 confirm
    build_require_confirm: bool = True

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
