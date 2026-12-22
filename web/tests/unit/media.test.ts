import { describe, expect, it } from "vitest";
import {
  CARD_IMAGES,
  cardImages,
  cardUrl,
  imageSrcSet,
  imgSrcDirective,
  loopbackOrigin,
  mediaHostsFrom,
  preconnectOrigins,
  referralUrl,
  whatsappUrl,
  safeLinkUrl,
  safeMediaUrl,
  sourceHosts,
  youtubeId,
} from "../../src/lib/media";

const CAPITAL = sourceHosts("https://www.constructoracapital.com/proyecto/1/x/envigado/1/axis");
const TEST_ORIGIN = "http://127.0.0.1:4410";

describe("safeMediaUrl", () => {
  it("keeps https images on the project's own host, with or without www", () => {
    const url = "https://www.constructoracapital.com/web_datas/a.webp";
    expect(safeMediaUrl(url, CAPITAL, null)).toBe(url);
    expect(safeMediaUrl("https://constructoracapital.com/a.webp", CAPITAL, null)).toBe(
      "https://constructoracapital.com/a.webp",
    );
  });

  it.each([
    ["another host", "https://cdn.example.com/a.webp"],
    ["http", "http://www.constructoracapital.com/a.webp"],
    ["a port", "https://www.constructoracapital.com:8443/a.webp"],
    ["credentials", "https://user:pass@www.constructoracapital.com/a.webp"],
    ["a fragment", "https://www.constructoracapital.com/a.webp#x"],
    ["javascript:", "javascript:alert(1)"],
    ["data:", "data:image/png;base64,AAAA"],
    ["a quote", 'https://www.constructoracapital.com/a".webp'],
    ["not a URL", "web_datas/a.webp"],
  ])("refuses %s", (_, url) => {
    expect(safeMediaUrl(url, CAPITAL, null)).toBeNull();
  });

  it("takes the local test server only when the build names it", () => {
    const url = `${TEST_ORIGIN}/portada.webp`;
    expect(safeMediaUrl(url, CAPITAL, TEST_ORIGIN)).toBe(url);
    expect(safeMediaUrl(url, CAPITAL, null)).toBeNull();
    expect(safeMediaUrl("http://127.0.0.1:8000/a.webp", CAPITAL, TEST_ORIGIN)).toBeNull();
  });

  // Not through MEDIA_TEST_ORIGIN itself: CI sets PUBLIC_MEDIA_TEST_ORIGIN for the whole job.
  it("a production build, without PUBLIC_MEDIA_TEST_ORIGIN, has no test server", () => {
    expect(loopbackOrigin(undefined)).toBeNull();
    expect(loopbackOrigin("")).toBeNull();
  });

  it.each([
    ["https", "https://127.0.0.1:4410"],
    ["another host", "http://localhost:4410"],
    ["a public host", "http://cdn.example.com"],
    ["not a URL", "127.0.0.1:4410"],
  ])("the test server must be http on 127.0.0.1, not %s", (_, value) => {
    expect(loopbackOrigin(value)).toBeNull();
  });

  it("the test server is the named origin, without its path", () => {
    expect(loopbackOrigin("http://127.0.0.1:4410/")).toBe(TEST_ORIGIN);
  });
});

describe("safeLinkUrl", () => {
  it("keeps https tours on any host", () => {
    expect(safeLinkUrl("https://my.matterport.com/show/?m=iqH19cR3bgj")).toBe(
      "https://my.matterport.com/show/?m=iqH19cR3bgj",
    );
  });

  it.each(["http://visualid-arq.com/x/", "javascript:alert(1)", "https://u:p@example.com/", "https://example.com:81/"])(
    "refuses %s",
    (url) => {
      expect(safeLinkUrl(url)).toBeNull();
    },
  );
});

describe("youtubeId", () => {
  it.each([
    "https://www.youtube.com/watch?v=J1X3F0aH4yI",
    "https://youtube.com/watch?v=J1X3F0aH4yI&t=10",
    "https://www.youtube.com/embed/J1X3F0aH4yI",
    "https://www.youtube-nocookie.com/embed/J1X3F0aH4yI",
    "https://youtu.be/J1X3F0aH4yI",
  ])("reads the id of %s", (url) => {
    expect(youtubeId(url)).toBe("J1X3F0aH4yI");
  });

  it.each([
    "https://www.youtube.com/watch?v=short",
    "https://www.youtube.com/watch?v=J1X3F0aH4yI%22",
    "https://youtube.evil.example/watch?v=J1X3F0aH4yI",
    "http://youtu.be/J1X3F0aH4yI",
    "https://www.youtube.com/user/J1X3F0aH4yI",
  ])("refuses %s", (url) => {
    expect(youtubeId(url)).toBeNull();
  });
});

describe("imageSrcSet and cardUrl", () => {
  const image = { url: "https://e.co/a.webp", thumbUrl: "https://e.co/a_mini.webp", width: 1000, thumbWidth: 350 };

  it("gives both files with their widths when both are known", () => {
    expect(imageSrcSet(image)).toBe("https://e.co/a_mini.webp 350w, https://e.co/a.webp 1000w");
  });

  it("gives nothing when a width or the small copy is missing", () => {
    expect(imageSrcSet({ ...image, width: null })).toBeUndefined();
    expect(imageSrcSet({ ...image, thumbWidth: null })).toBeUndefined();
    expect(imageSrcSet({ ...image, thumbUrl: null })).toBeUndefined();
  });

  it("cards use the small copy, or the original without one", () => {
    expect(cardUrl(image)).toBe("https://e.co/a_mini.webp");
    expect(cardUrl({ ...image, thumbUrl: null })).toBe("https://e.co/a.webp");
  });
});

describe("cardImages", () => {
  const photo = (n: number, thumb: boolean) => ({
    url: `https://e.co/${n}.webp`,
    thumbUrl: thumb ? `https://e.co/mini_${n}.webp` : null,
    width: null,
    thumbWidth: null,
  });

  it("gives the cover and the next ones, small copies when there are, up to the card's cap", () => {
    const images = Array.from({ length: 9 }, (_, n) => photo(n, n !== 1));
    expect(cardImages(images)).toEqual([
      "https://e.co/mini_0.webp",
      "https://e.co/1.webp",
      "https://e.co/mini_2.webp",
      "https://e.co/mini_3.webp",
      "https://e.co/mini_4.webp",
    ]);
    expect(CARD_IMAGES).toBe(5);
  });

  it("gives nothing without images", () => {
    expect(cardImages([])).toEqual([]);
  });
});

describe("mediaHostsFrom", () => {
  it("counts the card photos too", () => {
    expect(mediaHostsFrom([{ coverImageUrl: null, images: ["https://londonogomez.com/a.webp"] }])).toEqual([
      "https://londonogomez.com",
    ]);
  });

  it("lists each origin once, sorted, from covers and gallery images", () => {
    const hosts = mediaHostsFrom([
      { coverImageUrl: "https://londonogomez.com/a.webp" },
      {
        coverImageUrl: null,
        media: {
          images: [
            { url: "https://www.constructoracapital.com/a.webp", thumbUrl: "https://www.constructoracapital.com/m.webp", width: null, thumbWidth: null },
            { url: `${TEST_ORIGIN}/b.webp`, thumbUrl: null, width: null, thumbWidth: null },
          ],
          tours: ["https://my.matterport.com/show/?m=iqH19cR3bgj"],
          videoIds: ["J1X3F0aH4yI"],
        },
      },
      { coverImageUrl: "https://londonogomez.com/b.webp" },
    ]);
    expect(hosts).toEqual([TEST_ORIGIN, "https://londonogomez.com", "https://www.constructoracapital.com"]);
  });
});

describe("referralUrl", () => {
  it("adds the UTM tags and keeps the developer's own query", () => {
    expect(referralUrl("https://londonogomez.com/proyecto/?x=1", "primavela", "site")).toBe(
      "https://londonogomez.com/proyecto/?x=1&utm_source=sobreplano&utm_medium=referral&utm_campaign=primavela&utm_content=site",
    );
  });
});

describe("whatsappUrl", () => {
  it("opens the sales room's chat with a message that names Sobreplano", () => {
    const url = new URL(whatsappUrl("573001112233", "Torre Ñ & Cía"));
    expect(`${url.origin}${url.pathname}`).toBe("https://wa.me/573001112233");
    expect(url.searchParams.get("text")).toBe(
      "Hola, vi el proyecto Torre Ñ & Cía en Sobreplano (viviendasobreplano.com) y quiero más información.",
    );
  });
});

describe("mediaHostsFrom with floor plans", () => {
  it("adds the origins of the unit types' plans", () => {
    const plan = { url: "https://planos.example.com/p.webp", thumbUrl: null, width: null, thumbWidth: null };
    expect(mediaHostsFrom([{ coverImageUrl: null, unitTypes: [{ floorPlan: plan }, { floorPlan: null }] }])).toEqual([
      "https://planos.example.com",
    ]);
  });
});

describe("preconnectOrigins", () => {
  it("keeps the page's order, each origin once, at most four", () => {
    const urls = [
      "https://b.example/1.webp",
      null,
      "https://a.example/1.webp",
      "https://b.example/2.webp",
      "https://c.example/1.webp",
      "https://d.example/1.webp",
      "https://e.example/1.webp",
    ];
    expect(preconnectOrigins(urls)).toEqual([
      "https://b.example",
      "https://a.example",
      "https://c.example",
      "https://d.example",
    ]);
  });
});

describe("imgSrcDirective", () => {
  it("lists the origins, or gives nothing to add without any", () => {
    expect(imgSrcDirective(["https://a.example", "https://b.example"])).toBe("img-src https://a.example https://b.example");
    expect(imgSrcDirective([])).toBeNull();
  });
});
