import axios from "axios";

export const http = axios.create({ baseURL: "/api" });

// fetch("/api/commented-out") must not be reported
export function loadOrders() {
  return http.get("/orders/");
}

export function deleteOrder(id) {
  return http.delete(`/orders/${id}`);
}

export function createOrder(body) {
  return http.post("/orders/", body); // the backend only defines GET here
}

export async function missing() {
  return fetch("/api/nonexistent");
}

export async function dynamicCall(url) {
  return fetch(url);
}

export async function external() {
  return fetch("https://api.github.com/repos/x/y");
}

const note = "fetch('/api/in-a-string') is only text";
