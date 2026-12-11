# Compila el panel Vue y lo sirve como archivos estáticos.
FROM node:22-alpine AS compilar
WORKDIR /src
COPY package.json ./
RUN npm install --no-audit --no-fund
COPY index.html vite.config.js ./
COPY src ./src
RUN npm run build

FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=compilar /src/dist /usr/share/nginx/html
