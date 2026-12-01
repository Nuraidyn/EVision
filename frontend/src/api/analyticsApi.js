import { fastapiClient } from "./client";

export const listCountries = async () => {
  const res = await fastapiClient.get("/countries");
  return res.data;
};

export const listIndicators = async () => {
  const res = await fastapiClient.get("/indicators");
  return res.data;
};

export const fetchObservationsWithMeta = async (params, signal) => {
  const res = await fastapiClient.get("/observations", { params, signal });
  return {
    data: res.data,
    meta: {
      source: res.headers["x-data-source"] || "unknown",
      fetchedAt: res.headers["x-fetched-at"] || null,
      empty: res.headers["x-data-empty"] === "true",
    },
  };
};

export const createForecast = async ({ country, indicator, horizon_years }, signal) => {
  const res = await fastapiClient.post("/forecast", null, {
    params: { country, indicator, horizon_years },
    signal,
  });
  return res.data;
};

export const fetchLatestForecast = async ({ country, indicator }, signal) => {
  const res = await fastapiClient.get("/forecast/latest", { params: { country, indicator }, signal });
  return res.data;
};

export const fetchIncomeChat = async (payload, signal) => {
  const res = await fastapiClient.post("/income/chat", payload, { signal, timeout: 30000 });
  return res.data;
};

export const fetchWorldSnapshot = async ({ indicator, year } = {}, signal) => {
  const params = { indicator };
  if (year != null) params.year = year;
  const res = await fastapiClient.get("/observations/world", { params, signal });
  return res.data; // { year: number, data: { "US": 12345.6, ... } }
};
