# ==============================================================================
# IMPERIUM LIMS — Next.js Web Frontend Multi-Stage Dockerfile (web.Dockerfile)
#
# Hardened production image:
# - Multi-stage build minimizing layer surface
# - Unprivileged non-root user (UID 10001:10001)
# - Next.js Standalone build containing only necessary production dependencies
# - Built-in healthcheck
# ==============================================================================

# --- Stage 1: Base Runtime Environment ---
FROM node:22-alpine AS base
WORKDIR /app
RUN apk add --no-cache libc6-compat
ENV PNPM_HOME="/pnpm"
ENV PATH="$PNPM_HOME:$PATH"
RUN corepack enable && corepack prepare pnpm@9.15.4 --activate

# --- Stage 2: Dependencies Installation ---
FROM base AS deps
WORKDIR /app

# Copy monorepo dependency manifests
COPY package.json pnpm-workspace.yaml pnpm-lock.yaml ./
COPY apps/web/package.json apps/web/
COPY packages/api-client/package.json packages/api-client/
COPY packages/shared-types/package.json packages/shared-types/
COPY packages/config/package.json packages/config/

RUN pnpm install --frozen-lockfile

# --- Stage 3: Application Builder ---
FROM base AS builder
WORKDIR /app

COPY --from=deps /app/node_modules ./node_modules
COPY --from=deps /app/apps/web/node_modules ./apps/web/node_modules
COPY --from=deps /app/packages/api-client/node_modules ./packages/api-client/node_modules
COPY --from=deps /app/packages/shared-types/node_modules ./packages/shared-types/node_modules

COPY . .

# Set build-time environment variables
ENV NODE_ENV=production
ENV NEXT_TELEMETRY_DISABLED=1
ENV BUILD_STANDALONE=true
ENV NEXT_PUBLIC_API_URL=http://api:8000
ENV NEXT_PUBLIC_APP_ENV=development
ENV NEXT_PUBLIC_APP_NAME="Imperium LIMS"

# Build shared packages first, then the web app
RUN pnpm --filter @lims/shared-types build && \
    pnpm --filter @lims/api-client build && \
    pnpm --filter @lims/web build

# --- Stage 4: Minimal Production Runner ---
FROM node:22-alpine AS runner
WORKDIR /app

ENV NODE_ENV=production
ENV PORT=3000
ENV HOSTNAME="0.0.0.0"
ENV NEXT_TELEMETRY_DISABLED=1

# Create unprivileged system group and user
RUN addgroup --system --gid 10001 nextjs && \
    adduser --system --uid 10001 --ingroup nextjs nextjs

# Copy static assets and standalone server output
COPY --from=builder /app/apps/web/public ./apps/web/public
COPY --from=builder --chown=nextjs:nextjs /app/apps/web/.next/standalone ./
COPY --from=builder --chown=nextjs:nextjs /app/apps/web/.next/static ./apps/web/.next/static

USER nextjs:nextjs

EXPOSE 3000

HEALTHCHECK --interval=10s --timeout=5s --start-period=5s --retries=3 \
  CMD wget --no-verbose --tries=1 --spider http://127.0.0.1:3000/ || exit 1

CMD ["node", "apps/web/server.js"]
