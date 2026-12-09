import { describe, expect, it } from "vitest";
import { type ImageLike, markImage, settledState, syncPulse } from "../../src/lib/media-reveal";

function image(complete: boolean, naturalWidth: number) {
  const frame = { busy: true, removeAttribute: (name: string) => name === "aria-busy" && (frame.busy = false) };
  const img: ImageLike = { complete, naturalWidth, dataset: {}, closest: () => frame };
  return { img, frame };
}

describe("settledState", () => {
  it("reads images that finished before the script ran", () => {
    expect(settledState({ complete: true, naturalWidth: 350 })).toBe("loaded");
    expect(settledState({ complete: true, naturalWidth: 0 })).toBe("failed");
    expect(settledState({ complete: false, naturalWidth: 0 })).toBeNull();
  });
});

describe("markImage", () => {
  it("sets the state and stops the frame's pulse", () => {
    const { img, frame } = image(true, 350);
    markImage(img, "loaded");
    expect(img.dataset.state).toBe("loaded");
    expect(frame.busy).toBe(false);
  });

  it("marks a failure the same way, so the drawing shows", () => {
    const { img, frame } = image(true, 0);
    markImage(img, "failed");
    expect(img.dataset.state).toBe("failed");
    expect(frame.busy).toBe(false);
  });
});

describe("syncPulse", () => {
  it("puts only the media pulse on the document's clock", () => {
    const pulse = { animationName: "media-pulse", startTime: 812 as number | null };
    const shimmer = { animationName: "shimmer", startTime: 40 as number | null };
    syncPulse({ getAnimations: () => [pulse, shimmer] as unknown as Animation[] });
    expect(pulse.startTime).toBe(0);
    expect(shimmer.startTime).toBe(40);
  });
});
