"""应用配置：全部来自环境变量 / 根目录 .env。"""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # 应用
    app_name: str = "builder-api"
    app_version: str = "0.1.0"
    env: str = "local"
    log_level: str = "INFO"
    api_prefix: str = "/api"

    # HTTP
    cors_origins: str = "http://localhost:7100"
    control_plane_token: str = ""

    # 依赖
    database_url: str = "postgresql+asyncpg://builder:builder@localhost:7103/builder"
    redis_url: str = "redis://localhost:7104/0"

    # 外部服务
    builder_url: str = "http://localhost:7102"
    builder_model: str = ""
    builder_agent: str = ""
    aegra_base_url: str = "http://localhost:7105"
    ollama_base_url: str = "https://ollama.com"
    ollama_api_key: str = ""
    ollama_model: str = "gpt-oss:120b"

    # 通用 LLM Provider（deepseek/openai 走 OpenAI 兼容；ollama 走 Ollama 协议）
    llm_provider: str = "ollama"
    llm_base_url: str = ""
    llm_model: str = ""
    llm_api_key: str = ""

    # 代码来源白名单（逗号分隔的绝对路径）
    allowed_code_roots: str = ""

    # Agent 工作区根目录；留空 = 当前工作目录下 workspaces/
    workspaces_root: str = ""
    # 新建 Agent 时自动初始化的最小模板；留空 = 仓库内 agent-template-min
    agent_template_path: str = ""
    # 对话附件存放目录；留空 = workspaces/_attachments
    attachments_root: str = ""

    # 构建
    docker_bin: str = "docker"
    build_timeout_seconds: int = 900
    extract_timeout_seconds: int = 120

    # Aegra 运行时
    aegra_graph_id: str = "agent"
    aegra_docker_network: str = ""
    runtime_ready_timeout: int = 120

    # 构建期自动给流程图生成业务名称/条件
    graph_labeler_enabled: bool = True
    # 验收执行
    verify_case_timeout: int = 180

    # 运行时默认资源（可被 Agent runtime_config 覆盖）
    runtime_memory_mb: int = 1024
    runtime_cpus: float = 2.0
    runtime_pids_limit: int = 256
    runtime_max_concurrency: int = 2
    runtime_idle_minutes: int = 30
    # 同时存活的 draft 运行时上限（每个 Aegra 实例约占用 6 个 Postgres 连接）
    runtime_max_draft_instances: int = 4
    # 后台回收闲置 draft 运行时的检查间隔（秒）
    runtime_reaper_interval_seconds: int = 60
    # 每个 Agent 保留的最新 draft 镜像数量；release/thread/runtime 引用的镜像额外保留
    image_keep_drafts: int = 1
    # 后台回收旧镜像的检查间隔（秒）
    image_gc_interval_seconds: int = 1800

    # 模型计价（每百万 token，用于估算 cost）
    model_input_price_per_mtok: float = 0.27
    model_output_price_per_mtok: float = 1.10

    # Langfuse
    langfuse_base_url: str = ""

    # 密钥加密（自用；生产必须换）
    secret_key: str = "dev-insecure-change-me"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def allowed_code_root_list(self) -> list[str]:
        return [path.strip() for path in self.allowed_code_roots.split(",") if path.strip()]

    @property
    def auth_enabled(self) -> bool:
        return bool(self.control_plane_token)

    @property
    def template_path(self) -> str:
        from pathlib import Path

        if self.agent_template_path:
            return str(Path(self.agent_template_path).expanduser().resolve())
        return str(Path(__file__).resolve().parents[4] / "agent-template-min")

    @property
    def attachments_path(self) -> str:
        from pathlib import Path

        if self.attachments_root:
            return str(Path(self.attachments_root).expanduser().resolve())
        return str((Path(self.workspaces_path) / "_attachments").resolve())

    @property
    def workspaces_path(self) -> str:
        from pathlib import Path

        if self.workspaces_root:
            return str(Path(self.workspaces_root).expanduser().resolve())
        return str((Path.cwd() / "workspaces").resolve())


@lru_cache
def get_settings() -> Settings:
    return Settings()
