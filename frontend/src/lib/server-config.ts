// Server-only settings. The browser never talks to FastAPI directly: it calls this Next.js app,
// which forwards to the API with the token from an httpOnly cookie (see app/api/backend).
export const API_URL = process.env.API_URL ?? "http://localhost:8000";
export const TOKEN_COOKIE = "procura_token";
