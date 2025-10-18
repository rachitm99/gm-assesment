# syntax=docker/dockerfile:1
FROM node:20-alpine
WORKDIR /app
COPY package.json package-lock.json* pnpm-lock.yaml* yarn.lock* ./
RUN if [ -f package-lock.json ]; then npm ci; \
    elif [ -f pnpm-lock.yaml ]; then npm i -g pnpm && pnpm i --frozen-lockfile; \
    elif [ -f yarn.lock ]; then yarn install --frozen-lockfile; \
    else npm i; fi
COPY . .
EXPOSE 3000
CMD ["/bin/sh", "-c", "if [ -f package-lock.json ]; then npm run build && npm start; elif [ -f pnpm-lock.yaml ]; then pnpm build && pnpm start; elif [ -f yarn.lock ]; then yarn build && yarn start; else npm run build && npm start; fi"]
