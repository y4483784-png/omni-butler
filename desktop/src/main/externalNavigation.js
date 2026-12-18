function parseUrl(url) {
  try {
    return new URL(String(url || ""));
  } catch {
    return null;
  }
}

function isHttpUrl(parsed) {
  return Boolean(parsed && (parsed.protocol === "http:" || parsed.protocol === "https:"));
}

function isGoogleOauth(parsed) {
  if (!parsed) return false;
  return parsed.hostname.toLowerCase() === "accounts.google.com";
}

function isApiPath(parsed) {
  if (!parsed) return false;
  const path = parsed.pathname || "";
  return path === "/api" || path.startsWith("/api/");
}

function decideNavigation(url, origin) {
  const parsed = parseUrl(url);
  if (!parsed) return { action: "deny" };
  if (origin && parsed.origin === origin) return { action: "allow" };
  if (isGoogleOauth(parsed)) return { action: "allow" };
  if (isHttpUrl(parsed)) return { action: "external", url: parsed.href };
  return { action: "deny" };
}

function handleWillNavigate(event, url, origin, openExternal) {
  const decision = decideNavigation(url, origin);
  if (decision.action === "allow") return decision;
  if (event && typeof event.preventDefault === "function") event.preventDefault();
  if (decision.action === "external" && typeof openExternal === "function") {
    openExternal(decision.url);
  }
  return decision;
}

function windowOpenHandler(url, openExternal) {
  const parsed = parseUrl(url);
  if (isHttpUrl(parsed) && typeof openExternal === "function") openExternal(parsed.href);
  return { action: "deny" };
}

function recoverApiErrorPage(url, statusCode, origin, loadApp) {
  const parsed = parseUrl(url);
  if (!parsed) return false;
  const pageOrigin = origin || parsed.origin;
  if (parsed.origin !== pageOrigin) return false;
  if (!isApiPath(parsed)) return false;
  if (!(Number(statusCode) >= 400)) return false;
  if (typeof loadApp === "function") loadApp(`${pageOrigin}/`);
  return true;
}

module.exports = {
  decideNavigation,
  handleWillNavigate,
  recoverApiErrorPage,
  windowOpenHandler,
};
