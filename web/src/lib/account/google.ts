/**
 * Google's own button (SPEC 17a): Google Identity Services draws it in its iframe, so its logo is
 * always the official one. No One Tap: nothing opens by itself.
 */

export const GOOGLE_SCRIPT = "https://accounts.google.com/gsi/client";
/** The widest Google draws it. */
const MAX_WIDTH = 400;

type GoogleId = {
  initialize(options: {
    client_id: string;
    nonce: string;
    callback: (response: { credential?: string }) => void;
    auto_select: false;
    ux_mode: "popup";
  }): void;
  renderButton(container: HTMLElement, options: Record<string, string | number>): void;
};

declare global {
  interface Window {
    google?: { accounts: { id: GoogleId } };
  }
}

// Google refuses to sign in inside another app's browser (disallowed_useragent). Android marks
// every WebView with "; wv)"; the rest name themselves.
const IN_APP = /Instagram|FBAN|FBAV|FB_IAB|TikTok|musical_ly|Bytedance|LinkedInApp|; wv\)/i;

/** Whether the page is inside another app's browser, where Google's button would only fail. */
export function isInAppBrowser(userAgent: string): boolean {
  return IN_APP.test(userAgent);
}

let loading: Promise<GoogleId> | null = null;

function loadGoogle(): Promise<GoogleId> {
  loading ??= new Promise<GoogleId>((resolve, reject) => {
    const script = document.createElement("script");
    script.src = GOOGLE_SCRIPT;
    script.async = true;
    script.onload = () => (window.google ? resolve(window.google.accounts.id) : reject(new Error("no google")));
    script.onerror = () => reject(new Error("google did not load"));
    document.head.append(script);
  }).catch((error: unknown) => {
    loading = null; // the next time the window opens it tries again
    throw error;
  });
  return loading;
}

/** A random nonce, and its SHA-256 in hex for Google; Supabase gets the value and compares. */
export async function makeNonce(): Promise<{ value: string; hash: string }> {
  const hex = (bytes: Uint8Array) => [...bytes].map((byte) => byte.toString(16).padStart(2, "0")).join("");
  const value = hex(crypto.getRandomValues(new Uint8Array(32)));
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
  return { value, hash: hex(new Uint8Array(digest)) };
}

/** Draw the button in `container`. Rejects when Google's script does not load. */
export async function renderGoogleButton(
  container: HTMLElement,
  clientId: string,
  onCredential: (idToken: string, nonce: string) => void,
): Promise<void> {
  const [google, nonce] = await Promise.all([loadGoogle(), makeNonce()]);
  google.initialize({
    client_id: clientId,
    nonce: nonce.hash,
    // Closing or cancelling Google's window calls nothing: ours just stays open.
    callback: ({ credential }) => credential && onCredential(credential, nonce.value),
    auto_select: false,
    ux_mode: "popup",
  });
  google.renderButton(container, {
    type: "standard",
    theme: "outline",
    size: "large",
    shape: "rectangular",
    text: "continue_with",
    logo_alignment: "center",
    locale: "es",
    width: Math.min(MAX_WIDTH, container.clientWidth),
  });
}
