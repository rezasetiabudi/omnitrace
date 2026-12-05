import { http } from "./client";
import type { CommandCenter, Distributor, Location } from "./types";

export const catalogApi = {
    locations: (query?: { type?: string; region_code?: string }) =>
        http.get<Location[]>("/locations", query),
    distributors: (query?: { region_code?: string }) =>
        http.get<Distributor[]>("/distributors", query),
    skus: () => http.get<string[]>("/skus"),
    commandCenter: () => http.get<CommandCenter>("/command-center/stock"),
};
