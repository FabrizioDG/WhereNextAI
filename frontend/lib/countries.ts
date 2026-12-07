import countriesData from "./countries.json";

export interface Country {
  code: string;
  name: string;
  continent: string;
  aliases: string[];
}

export const COUNTRIES = countriesData as Country[];

export const CONTINENTS = [
  "Africa",
  "Asia",
  "Europe",
  "North America",
  "South America",
  "Oceania",
] as const;

export type Continent = (typeof CONTINENTS)[number];

export function countriesForContinent(continent: Continent | ""): Country[] {
  if (!continent) {
    return COUNTRIES;
  }
  return COUNTRIES.filter((country) => country.continent === continent);
}
