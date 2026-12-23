FROM mcr.microsoft.com/playwright:v1.51.0-jammy
WORKDIR /srv/browser-worker
COPY package.json ./
RUN npm install --omit=dev --ignore-scripts
COPY server.mjs ./server.mjs
USER pwuser
ENV PORT=3030
EXPOSE 3030
CMD ["node", "server.mjs"]
