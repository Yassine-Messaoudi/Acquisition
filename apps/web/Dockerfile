FROM node:24-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci

FROM node:24-alpine AS build
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
COPY --from=deps /app/node_modules ./node_modules
COPY . .
RUN npm run build

FROM node:24-alpine
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
RUN addgroup -S caw && adduser -S caw -G caw
COPY --from=build --chown=caw:caw /app/.next/standalone ./
COPY --from=build --chown=caw:caw /app/.next/static ./.next/static
USER caw
EXPOSE 3000
CMD ["node", "server.js"]
