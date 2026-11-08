FROM node:22-bookworm-slim AS web-build
WORKDIR /build
COPY frontend/package*.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY frontend/ ./
ARG NEXT_PUBLIC_SUPABASE_URL
ARG NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY
ENV NEXT_PUBLIC_SUPABASE_URL=$NEXT_PUBLIC_SUPABASE_URL NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY=$NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM node:22-bookworm-slim AS runtime
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-venv libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY ai/requirements*.txt /app/ai/
RUN python3 -m venv /opt/ghai && /opt/ghai/bin/pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu && /opt/ghai/bin/pip install --no-cache-dir -r /app/ai/requirements-train.txt
COPY ai/ghai /app/ai/ghai
COPY ai/datasets/registry/public-datasets.json /app/ai/datasets/registry/public-datasets.json
COPY deploy/model/ /app/ai/runs/
COPY --from=web-build /build/.next/standalone /app/frontend/
COPY --from=web-build /build/.next/static /app/frontend/.next/static
COPY --from=web-build /build/public /app/frontend/public
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0 GHAI_PYTHON=/opt/ghai/bin/python GHAI_REQUIRE_AUTH=on OMP_NUM_THREADS=2 MKL_NUM_THREADS=2
RUN chown -R node:node /app
USER node
WORKDIR /app/frontend
EXPOSE 3000
CMD ["node", "server.js"]
