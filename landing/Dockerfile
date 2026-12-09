# syntax=docker/dockerfile:1
# The landing page as static files behind nginx:  docker build -t inkfield-landing landing

FROM node:26-slim AS build
WORKDIR /landing
COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginx:1.30-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /landing/dist /usr/share/nginx/html
EXPOSE 80
