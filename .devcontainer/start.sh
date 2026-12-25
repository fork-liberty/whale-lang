#!/usr/bin/env bash
# 每次 codespace 启动时自动执行：拉起聊天室；在 AI 那台机器上准备 Ollama + 8B 模型
set +e

# 1) 聊天室（老机器）
cd /workspaces/whale-lang/.cloud-apps/chat 2>/dev/null && {
  pgrep -f chat_server.py >/dev/null || setsid nohup python3 -u chat_server.py >> chat.log 2>&1 &
}

# 2) AI 小模型（仅 musical 开头的这台）
case "$CODESPACE_NAME" in
  musical*)
    if ! command -v ollama >/dev/null 2>&1 && [ ! -x /usr/bin/ollama ]; then
      (
        curl -fsSL https://ollama.com/download/ollama-linux-amd64.tgz -o /tmp/ollama.tgz &&
        sudo tar -C /usr -xzf /tmp/ollama.tgz
      ) >> /tmp/ai_setup.log 2>&1
    fi
    if ! pgrep -f "ollama serve" >/dev/null; then
      setsid nohup /usr/bin/ollama serve >> /tmp/ai_serve.log 2>&1 &
      sleep 5
    fi
    if ! /usr/bin/ollama list 2>/dev/null | grep -q "qwen3:8b"; then
      setsid nohup /usr/bin/ollama pull qwen3:8b >> /tmp/ai_pull.log 2>&1 &
    fi
    ;;
esac

exit 0
