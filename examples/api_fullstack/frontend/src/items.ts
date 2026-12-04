import axios from "axios";

const API_ROOT = "/v2";

export async function getItem(id: number): Promise<unknown> {
  const response = await fetch(`${API_ROOT}/items/${id}`);
  return response.json();
}

export const createItem = (body: object) => axios.post<object>(API_ROOT + "/items/", body);

export const ping = () => fetch(`${import.meta.env.VITE_API_URL}/ping`);

export const stats = () => fetch("/admin/stats", { method: "GET" });
