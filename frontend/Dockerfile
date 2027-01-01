# node:22-alpine hat offizielle ARM64 Unterstützung ✓
FROM node:22-alpine AS builder
WORKDIR /app
# Empty: the page calls its own address, and nginx passes /api on to the backend.
ARG VITE_API_URL=
ARG VITE_BASE=/
ARG VITE_APP_VERSION=0.2.24
ARG VITE_DEPLOYMENT=local
ARG VITE_INSTITUTION=Meine Institution
ENV VITE_API_URL=$VITE_API_URL \
    VITE_BASE=$VITE_BASE \
    VITE_APP_VERSION=$VITE_APP_VERSION \
    VITE_DEPLOYMENT=$VITE_DEPLOYMENT \
    VITE_INSTITUTION=$VITE_INSTITUTION
COPY package*.json ./
RUN npm ci
COPY . .
RUN npm run build

# nginx:alpine hat offizielle ARM64 Unterstützung ✓
FROM nginx:alpine
COPY --from=builder /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
