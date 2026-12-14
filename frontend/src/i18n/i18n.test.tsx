import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { AssistantPanel } from "../components/AssistantPanel";
import { LanguageSelector } from "../components/LanguageSelector";
import { I18nProvider } from "./I18nContext";
import { filterLanguages, SUPPORTED_LANGUAGES } from "./languages";
import { LOCALE_CATALOGS, translateKey } from "./translator";

function collectLeafKeys(obj: Record<string, unknown>, prefix = ""): string[] {
  const keys: string[] = [];
  for (const [k, val] of Object.entries(obj)) {
    const path = prefix ? `${prefix}.${k}` : k;
    if (val && typeof val === "object" && !Array.isArray(val)) {
      keys.push(...collectLeafKeys(val as Record<string, unknown>, path));
    } else {
      keys.push(path);
    }
  }
  return keys;
}

function getValueByPath(obj: Record<string, unknown>, path: string): unknown {
  let curr: unknown = obj;
  for (const part of path.split(".")) {
    if (curr && typeof curr === "object" && part in (curr as Record<string, unknown>)) {
      curr = (curr as Record<string, unknown>)[part];
    } else {
      return undefined;
    }
  }
  return curr;
}

describe("Smart Division 22-language i18n system", () => {
  afterEach(() => {
    cleanup();
    localStorage.clear();
    document.documentElement.lang = "en";
    document.documentElement.dir = "ltr";
    vi.restoreAllMocks();
  });

  it("includes all 22 languages with complete non-empty keys matching English schema", () => {
    const expectedCodes = [
      "en",
      "te",
      "hi",
      "ta",
      "kn",
      "ml",
      "bn",
      "mr",
      "gu",
      "pa",
      "or",
      "as",
      "sa",
      "ur",
      "es",
      "fr",
      "de",
      "zh",
      "ja",
      "ar",
      "pt",
      "ru",
    ];
    expect(SUPPORTED_LANGUAGES).toHaveLength(22);
    expect(SUPPORTED_LANGUAGES.map((l) => l.code).sort()).toEqual([...expectedCodes].sort());

    const enCatalog = LOCALE_CATALOGS.en as Record<string, unknown>;
    const leafKeys = collectLeafKeys(enCatalog);
    expect(leafKeys.length).toBeGreaterThan(150);

    for (const lang of SUPPORTED_LANGUAGES) {
      const catalog = LOCALE_CATALOGS[lang.code] as Record<string, unknown> | undefined;
      expect(catalog).toBeDefined();
      for (const key of leafKeys) {
        const val = getValueByPath(catalog!, key);
        const enVal = getValueByPath(enCatalog, key);
        if (Array.isArray(enVal)) {
          expect(Array.isArray(val), `${lang.code}.${key} should be an array`).toBe(true);
          expect((val as unknown[]).length, `${lang.code}.${key} length`).toBe(enVal.length);
          for (const item of val as string[]) {
            expect(item.trim().length, `${lang.code}.${key} item non-empty`).toBeGreaterThan(0);
          }
        } else {
          expect(typeof val, `${lang.code}.${key} should be string`).toBe("string");
          expect((val as string).trim().length, `${lang.code}.${key} non-empty`).toBeGreaterThan(
            0,
          );
        }
      }
    }
  });

  it("supports RTL metadata for Arabic and Urdu and falls back cleanly to English", () => {
    const rtlCodes = SUPPORTED_LANGUAGES.filter((l) => l.dir === "rtl").map((l) => l.code);
    expect(rtlCodes.sort()).toEqual(["ar", "ur"]);

    const custom = {
      en: { nav: { brand: "Smart Division", greeting: "Hello {{name}}" } },
      hi: { nav: { brand: "Smart Division" } },
    };
    expect(translateKey("hi", "nav.greeting", { name: "Asha" }, undefined, custom)).toBe(
      "Hello Asha",
    );

    expect(filterLanguages("हिन्दी").map((l) => l.code)).toContain("hi");
    expect(filterLanguages("اردو").map((l) => l.code)).toContain("ur");
    expect(filterLanguages("arabic").map((l) => l.code)).toContain("ar");
  });

  it("filters and switches languages dynamically in LanguageSelector and applies RTL", () => {
    const onSelect = vi.fn();
    render(
      <I18nProvider language="en" onChangeLanguage={onSelect}>
        <LanguageSelector />
      </I18nProvider>,
    );

    expect(document.documentElement.dir).toBe("ltr");
    fireEvent.click(screen.getByTestId("language-selector-trigger"));
    fireEvent.change(screen.getByTestId("language-search-input"), { target: { value: "arabic" } });
    fireEvent.click(screen.getByTestId("language-option-ar"));

    expect(onSelect).toHaveBeenCalledWith("ar");
    expect(document.documentElement.dir).toBe("rtl");
    expect(document.documentElement.lang).toBe("ar");

    fireEvent.click(screen.getByTestId("language-selector-trigger"));
    fireEvent.change(screen.getByTestId("language-search-input"), { target: { value: "اردو" } });
    fireEvent.click(screen.getByTestId("language-option-ur"));
    expect(document.documentElement.dir).toBe("rtl");
    expect(document.documentElement.lang).toBe("ur");
  });

  it("isolates per-account language preferences and persists updates via PATCH /auth/me", async () => {
    const fetchMock = vi.fn().mockImplementation((url: string, init?: RequestInit) => {
      if (url.endsWith("/auth/login") && init?.method === "POST") {
        const body = JSON.parse(String(init.body));
        const isOwnerA = body.email === "ownerA@example.com";
        return Promise.resolve(
          new Response(
            JSON.stringify({
              access_token: isOwnerA ? "tok-a" : "tok-b",
              token_type: "bearer",
              user: {
                id: isOwnerA ? "u-a" : "u-b",
                email: body.email,
                display_name: isOwnerA ? "Owner A" : "Owner B",
                status: "active",
                preferred_language: isOwnerA ? "te" : "hi",
                created_at: "2026-12-14T10:00:00Z",
              },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      if (url.endsWith("/auth/me") && init?.method === "PATCH") {
        const body = JSON.parse(String(init.body));
        return Promise.resolve(
          new Response(
            JSON.stringify({
              id: "u-a",
              email: "ownerA@example.com",
              display_name: "Owner A",
              status: "active",
              preferred_language: body.preferred_language ?? "ar",
              created_at: "2026-12-14T10:00:00Z",
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      if (url.includes("/projects")) {
        return Promise.resolve(
          new Response(JSON.stringify([]), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }
      return Promise.resolve(new Response("{}", { status: 404 }));
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);

    // Login Owner A (Telugu stored in account)
    fireEvent.change(screen.getByLabelText("Email address"), {
      target: { value: "ownerA@example.com" },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "secret123" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByText("మీ భూమి విభజన ప్రాజెక్టులు")).toBeInTheDocument();
    expect(document.documentElement.lang).toBe("te");
    expect(document.documentElement.dir).toBe("ltr");

    // Open Profile & Language modal and switch Owner A to Arabic (RTL)
    fireEvent.click(screen.getByTestId("open-profile-settings-btn"));
    fireEvent.click(screen.getByTestId("profile-lang-ar"));
    fireEvent.click(screen.getByTestId("save-profile-language-btn"));

    await waitFor(() => {
      expect(document.documentElement.dir).toBe("rtl");
      expect(document.documentElement.lang).toBe("ar");
    });

    // Close modal, sign out, and sign in Owner B (Hindi stored in account)
    fireEvent.click(screen.getAllByRole("button", { name: "إغلاق" })[0]);
    fireEvent.click(screen.getByRole("button", { name: "تسجيل الخروج" }));

    expect(await screen.findByLabelText("Email address")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Email address"), {
      target: { value: "ownerB@example.com" },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "secret123" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByText("आपकी भूमि विभाजन परियोजनाएँ")).toBeInTheDocument();
    expect(document.documentElement.lang).toBe("hi");
    expect(document.documentElement.dir).toBe("ltr");
  });

  it("renders AssistantPanel prompts and sends active language parameter", async () => {
    const fetchMock = vi.fn().mockImplementation((url: string, init?: RequestInit) => {
      if (url.endsWith("/assistant/messages") && (!init?.method || init.method === "GET")) {
        return Promise.resolve(
          new Response(JSON.stringify({ messages: [], actions: [] }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }
      if (url.endsWith("/assistant/messages") && init?.method === "POST") {
        const body = JSON.parse(String(init.body));
        expect(body.language).toBe("hi");
        return Promise.resolve(
          new Response(
            JSON.stringify({
              user_message: {
                id: "m1",
                role: "user",
                content: body.content,
                intent: "status_explanation",
                tool_trace: null,
                created_at: "2026-12-14T10:00:00Z",
              },
              assistant_message: {
                id: "m2",
                role: "assistant",
                content: "प्रोजेक्ट सारांश (हिन्दी): क्षेत्रफल 6000.00 m²",
                intent: "status_explanation",
                tool_trace: { response_language: "hi", ai_provider: "deterministic" },
                created_at: "2026-12-14T10:00:01Z",
              },
              pending_action: null,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      return Promise.resolve(new Response("{}", { status: 404 }));
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <I18nProvider language="hi">
        <AssistantPanel
          token="tok"
          projectId="proj-1"
          layouts={[]}
          onActionExecuted={vi.fn()}
          onClose={vi.fn()}
        />
      </I18nProvider>,
    );

    const hindiPrompt = await screen.findByRole("button", {
      name: "वर्तमान परियोजना स्थिति समझाएँ",
    });
    fireEvent.click(hindiPrompt);

    expect(
      await screen.findByText(/प्रोजेक्ट सारांश \(हिन्दी\): क्षेत्रफल 6000\.00 m²/),
    ).toBeInTheDocument();
  });
});
