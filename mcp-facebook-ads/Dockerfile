FROM python:3.10-alpine
WORKDIR /app
# Git tag of mcp-proxy. It is part of the install line, so changing it invalidates the cached layer.
ARG MCP_PROXY_VERSION=v0.15.3
RUN apk add --no-cache nodejs npm git && \
    pip install uv && \
    uv tool install "git+https://github.com/sparfenyuk/mcp-proxy@${MCP_PROXY_VERSION}" && \
    git clone https://github.com/gomarble-ai/facebook-ads-mcp-server/ && \
    cd facebook-ads-mcp-server && \
    cp ./requirements.txt /app

RUN cd /app && pip install --no-cache-dir -r requirements.txt
RUN cd /app/facebook-ads-mcp-server && \
    cp ./server.py /app

ENV FB_TOKEN=dummy_facebook_access_token

# Command to run the MCP server. 
# The Facebook token must be provided via --fb-token argument.
# mcp-proxy answers 421 to any Host that is not loopback or listed in --allowed-host.
# Keep the flag here and not in a compose command: images built earlier may not know it.
CMD ["sh", "-c", "/root/.local/bin/mcp-proxy --host=0.0.0.0 --port=8096 --allow-origin=* --allowed-host \"${APP_HOSTNAME:-localhost}\" --pass-environment python server.py -- --fb-token $FB_TOKEN"]
