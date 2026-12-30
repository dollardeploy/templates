FROM python:3.10-alpine
ARG MCP_PROXY_VERSION=v0.15.3
RUN apk add --no-cache nodejs npm git && \
    pip install uv && \
    uv tool install "git+https://github.com/sparfenyuk/mcp-proxy@${MCP_PROXY_VERSION}" && \
    git clone https://github.com/huksley/frappe_mcp_server/ && \
    cd frappe_mcp_server && \
    npm install && \
    npm run build

WORKDIR /frappe_mcp_server
# mcp-proxy answers 421 to any Host header which is not local or listed in --allowed-host
CMD ["sh", "-c", "exec /root/.local/bin/mcp-proxy --host=0.0.0.0 --port=8096 '--allow-origin=*' --allowed-host \"${APP_HOSTNAME:-localhost}\" --pass-environment npm run start"]
