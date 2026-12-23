import { expect, test } from "vitest";
import userEvent from "@testing-library/user-event";
import { fireEvent, screen, waitFor } from "@test/render";
import { renderApp } from "@test/router";
import { apiCalls, jsonResponse, mockApi } from "@test/api";

const credentials = {
  email: "ana@example.test",
  password: "  parola-salvata-123  ",
};

async function openLogin() {
  mockApi({
    "POST /auth/login": jsonResponse({ error: "invalid_credentials" }, 401),
  });
  await renderApp({ at: "/login", signedIn: false });
  const email = await screen.findByLabelText<HTMLInputElement>("Email");
  const password = screen.getByLabelText<HTMLInputElement>("Parolă");
  return {
    email,
    password,
    submit: screen.getByRole("button", { name: "Intră în cont" }),
  };
}

test("login identifies the username and current password for saved credentials", async () => {
  const { email, password } = await openLogin();
  expect(email).toHaveAttribute("type", "email");
  expect(email).toHaveAttribute("autocomplete", "username");
  expect(password).toHaveAttribute("autocomplete", "current-password");
  expect(password).toHaveAttribute("type", "password");
  expect(email.form).toBe(password.form);
});

test("autofill without input events is submitted and survives a failed login", async () => {
  const { email, password, submit } = await openLogin();
  // Model a password manager filling native controls without React events.
  email.value = credentials.email;
  password.value = credentials.password;
  await userEvent.click(submit);
  await waitFor(() =>
    expect(apiCalls().find((c) => c.path === "/auth/login")?.body).toEqual(
      credentials,
    ),
  );
  await screen.findByRole("alert");
  expect(email).toHaveValue(credentials.email);
  expect(password).toHaveValue(credentials.password);
  expect(email).toBe(screen.getByLabelText("Email"));
  expect(password).toBe(screen.getByLabelText("Parolă"));
});

test("normal typing uses the same login request", async () => {
  const { email, password, submit } = await openLogin();
  await userEvent.type(email, credentials.email);
  await userEvent.type(password, credentials.password);
  await userEvent.click(submit);
  await waitFor(() =>
    expect(apiCalls().find((c) => c.path === "/auth/login")?.body).toEqual(
      credentials,
    ),
  );
});

test("a password manager submitting the form directly uses the filled values", async () => {
  const { email, password } = await openLogin();
  email.value = credentials.email;
  password.value = credentials.password;
  fireEvent.submit(email.form!);
  await waitFor(() =>
    expect(apiCalls().find((c) => c.path === "/auth/login")?.body).toEqual(
      credentials,
    ),
  );
});
