# BuildKit is required for RUN --mount; use its bundled frontend to avoid
# fetching an additional Dockerfile parser image from Docker Hub.

FROM node:22-alpine AS builder

ENV NEXT_TELEMETRY_DISABLED=1
WORKDIR /app

RUN apk add --no-cache bash \
    && apk upgrade --no-cache
RUN corepack enable && corepack prepare pnpm@10.28.2 --activate

COPY package.json pnpm-lock.yaml* pnpm-workspace.yaml* .npmrc* ./
RUN --mount=type=cache,id=averqel-pnpm-store,target=/root/.local/share/pnpm/store \
    pnpm install --frozen-lockfile

COPY . .
ARG NEXT_PROXY_TARGET=http://api:1000
ARG GIT_VERSION=development
ARG GIT_SHA=unknown
ARG BUILD_TIMESTAMP=unknown
ARG DESKTOP_DOWNLOAD_BASE_URL=https://github.com/sainibhaowal/AverQel/releases/latest/download
ENV NEXT_PROXY_TARGET=${NEXT_PROXY_TARGET}
ENV NEXT_PUBLIC_APP_VERSION=${GIT_VERSION}
ENV NEXT_PUBLIC_GIT_SHA=${GIT_SHA}
ENV NEXT_PUBLIC_BUILD_TIMESTAMP=${BUILD_TIMESTAMP}
ENV NEXT_PUBLIC_DESKTOP_DOWNLOAD_BASE_URL=${DESKTOP_DOWNLOAD_BASE_URL}
RUN mkdir -p public/dashboard/deployment \
    && printf '{"version":"%s","git_sha":"%s"}\n' "$GIT_VERSION" "$GIT_SHA" \
      > "public/dashboard/deployment/${GIT_SHA}.json" \
    && pnpm build

FROM node:22-alpine AS runner

ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    HOSTNAME=0.0.0.0 \
    PORT=1030
WORKDIR /app

RUN apk upgrade --no-cache \
    && rm -rf /usr/local/lib/node_modules/npm \
    && rm -f /usr/local/bin/npm /usr/local/bin/npx \
    && addgroup -g 1001 -S nodejs \
    && adduser -S nextjs -u 1001 -G nodejs
COPY --from=builder --chown=nextjs:nodejs /app/.next/standalone ./
COPY --from=builder --chown=nextjs:nodejs /app/.next/static ./.next/static
COPY --from=builder --chown=nextjs:nodejs /app/public ./public

USER nextjs
EXPOSE 1030
CMD ["node", "server.js"]
