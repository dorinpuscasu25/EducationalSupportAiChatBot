import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { act, render, screen, within } from "@test/render";
import userEvent from "@testing-library/user-event";
import { InstallProvider } from "@context/install.context";
import { InstallApp } from ".";

beforeEach(() => {
  vi.stubGlobal("isSecureContext", true);
  vi.spyOn(navigator, "userAgent", "get").mockReturnValue("iPhone");
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function open(withSettings = false) {
  return render(
    <InstallProvider>
      <InstallApp banner />
      {withSettings && <InstallApp />}
    </InstallProvider>,
  );
}

function offerInstall(outcome: "accepted" | "dismissed") {
  const prompt = vi.fn().mockResolvedValue(undefined);
  const event = Object.assign(
    new Event("beforeinstallprompt", { cancelable: true }),
    {
      prompt,
      userChoice: Promise.resolve({ outcome }),
    },
  );
  act(() => {
    window.dispatchEvent(event);
  });
  expect(event.defaultPrevented).toBe(true);
  return prompt;
}

test("iPhone sees installation on the first visit without a native prompt", async () => {
  open();
  await userEvent.click(
    screen.getByRole("button", { name: "Cum instalez aplicația?" }),
  );
  expect(
    screen.getByText(/Deschide această adresă în Safari/),
  ).toBeInTheDocument();
  expect(screen.getByText(/Adaugă pe ecranul principal/)).toBeInTheDocument();
  expect(screen.getByText(/iOS \/ iPadOS 16.4/)).toBeInTheDocument();
});

test("Android offers manual installation while waiting for the browser event", async () => {
  vi.spyOn(navigator, "userAgent", "get").mockReturnValue("Android");
  open();
  await userEvent.click(
    screen.getByRole("button", { name: "Cum instalez aplicația?" }),
  );
  expect(screen.getByText(/În Chrome sau Edge/)).toBeInTheDocument();
});

test("a native prompt is invoked by the click and hidden after acceptance", async () => {
  open();
  const prompt = offerInstall("accepted");
  await userEvent.click(
    screen.getByRole("button", { name: "Instalează aplicația" }),
  );
  expect(prompt).toHaveBeenCalledOnce();
  expect(
    screen.queryByRole("region", { name: "Instalare aplicație" }),
  ).not.toBeInTheDocument();
});

test("a declined native prompt is never reused and manual instructions remain", async () => {
  open();
  const prompt = offerInstall("dismissed");
  await userEvent.click(
    screen.getByRole("button", { name: "Instalează aplicația" }),
  );
  await userEvent.click(
    screen.getByRole("button", { name: "Cum instalez aplicația?" }),
  );
  expect(prompt).toHaveBeenCalledOnce();
  expect(screen.getByText(/Adaugă pe ecranul principal/)).toBeInTheDocument();
});

test("closing the banner keeps installation available in Settings", async () => {
  open(true);
  await userEvent.click(
    screen.getByRole("button", { name: "Închide invitația de instalare" }),
  );
  const settings = screen.getByRole("region", { name: "Instalare aplicație" });
  await userEvent.click(
    within(settings).getByRole("button", { name: "Cum instalez aplicația?" }),
  );
  expect(
    within(settings).getByText(/Adaugă pe ecranul principal/),
  ).toBeInTheDocument();
});

test("installation via the browser menu removes the banner", () => {
  open();
  act(() => {
    window.dispatchEvent(new Event("appinstalled"));
  });
  expect(
    screen.queryByRole("region", { name: "Instalare aplicație" }),
  ).not.toBeInTheDocument();
});

test("an installed iPhone app does not advertise installation", () => {
  Object.defineProperty(navigator, "standalone", {
    configurable: true,
    value: true,
  });
  try {
    open();
    expect(
      screen.queryByRole("region", { name: "Instalare aplicație" }),
    ).not.toBeInTheDocument();
  } finally {
    Reflect.deleteProperty(navigator, "standalone");
  }
});

test("an insecure phone URL explains why installation and push cannot work", () => {
  vi.stubGlobal("isSecureContext", false);
  open();
  expect(screen.getByText(/adresa HTTPS/)).toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "Cum instalez aplicația?" }),
  ).not.toBeInTheDocument();
});
