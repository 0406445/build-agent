/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** 后端 API 根地址，例如 http://localhost:7201/api */
  readonly VITE_API_BASE_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
