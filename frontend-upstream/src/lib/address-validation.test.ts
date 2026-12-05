import { describe, expect, it } from "vitest";

import {
  countryHasSubdivisions,
  countryRequiresPostalCode,
  getAllCountries,
  getCitiesForCountryAndState,
  getRegionLabel,
  getStatesForCountry,
  isValidCityForSelection,
  isValidStateForCountry,
  validateCheckoutForm,
} from "@/lib/address-validation";

describe("address-validation (international checkout)", () => {
  it("provides worldwide countries and dynamic subdivisions", () => {
    const countries = getAllCountries();
    expect(countries.length).toBeGreaterThan(150);
    expect(countries.some((c) => c.isoCode === "IN")).toBe(true);
    expect(countries.some((c) => c.isoCode === "US")).toBe(true);
    expect(countries.some((c) => c.isoCode === "CA")).toBe(true);
    expect(countries.some((c) => c.isoCode === "AU")).toBe(true);
    expect(countries.some((c) => c.isoCode === "DE")).toBe(true);

    expect(getStatesForCountry("IN").some((s) => s.name === "Tamil Nadu")).toBe(true);
    expect(getStatesForCountry("US").some((s) => s.name === "California")).toBe(true);
    expect(getStatesForCountry("CA").some((s) => s.name === "Ontario")).toBe(true);
    expect(getStatesForCountry("AU").some((s) => s.name === "New South Wales")).toBe(true);
    expect(getStatesForCountry("DE").some((s) => s.name === "Bavaria")).toBe(true);

    expect(getRegionLabel("CA")).toBe("Province / Territory");
    expect(getRegionLabel("AE")).toBe("Emirate");
    expect(getRegionLabel("JP")).toBe("Prefecture");
  });

  it("detects incompatible state when changing countries", () => {
    expect(isValidStateForCountry("IN", "Tamil Nadu")).toBe(true);
    expect(isValidStateForCountry("US", "Tamil Nadu")).toBe(false);
    expect(isValidStateForCountry("US", "California")).toBe(true);
    expect(isValidStateForCountry("DE", "California")).toBe(false);
  });

  it("validates empty required fields, alphabetic phone, and invalid email", () => {
    const res = validateCheckoutForm({
      name: "   ",
      phone: "98765abc10",
      email: "bad-email",
      country: "IN",
      state: "",
      city: "",
      address: "",
      pincode: "123",
    });

    expect(res.errors.name).toBeDefined();
    expect(res.errors.phone).toMatch(/letters/i);
    expect(res.errors.email).toBeDefined();
    expect(res.errors.state).toBeDefined();
    expect(res.errors.city).toBeDefined();
    expect(res.errors.address).toBeDefined();
    expect(res.errors.pincode).toBeDefined();
    expect(res.normalizedPhone).toBeNull();
  });

  it("validates international addresses across IN, US, CA, AU, and DE", () => {
    const cases = [
      {
        name: "Ananya Rao",
        phone: "98765 43210",
        email: " ananya@example.in ",
        country: "IN",
        state: "Tamil Nadu",
        city: "Chennai",
        address: "12 Besant Avenue, Adyar",
        pincode: "600020",
        expectedPhone: "+919876543210",
      },
      {
        name: "Jane O'Connor",
        phone: "(415) 555-2671",
        email: "jane@example.com",
        country: "US",
        state: "California",
        city: "San Francisco",
        address: "500 Howard Street",
        pincode: "94105",
        expectedPhone: "+14155552671",
      },
      {
        name: "Jean-Luc Picard",
        phone: "416-555-0199",
        email: "jean@example.ca",
        country: "CA",
        state: "Ontario",
        city: "Toronto",
        address: "100 Queen Street West",
        pincode: "M5V 2T6",
        expectedPhone: "+14165550199",
      },
      {
        name: "Liam Nguyen",
        phone: "0412 345 678",
        email: "liam@example.au",
        country: "AU",
        state: "New South Wales",
        city: "Sydney",
        address: "1 George Street",
        pincode: "2000",
        expectedPhone: "+61412345678",
      },
      {
        name: "Müller Hans",
        phone: "030 1234567",
        email: "hans@example.de",
        country: "DE",
        state: "Bavaria",
        city: "Munich",
        address: "Marienplatz 1",
        pincode: "80331",
        expectedPhone: "+49301234567",
      },
    ];

    for (const c of cases) {
      const { errors, normalizedPhone } = validateCheckoutForm(c);
      expect(errors).toEqual({});
      expect(normalizedPhone).toBe(c.expectedPhone);
    }
  });

  it("rejects invalid country-specific postal codes", () => {
    const usInvalid = validateCheckoutForm({
      name: "Test User",
      phone: "+14155552671",
      email: "user@example.com",
      country: "US",
      state: "California",
      city: "San Francisco",
      address: "500 Howard St",
      pincode: "ABCDE",
    });
    expect(usInvalid.errors.pincode).toBeDefined();

    const deInvalid = validateCheckoutForm({
      name: "Hans",
      phone: "+49301234567",
      email: "hans@example.de",
      country: "DE",
      state: "Bavaria",
      city: "Munich",
      address: "Marienplatz 1",
      pincode: "123",
    });
    expect(deInvalid.errors.pincode).toBeDefined();
  });

  it("supports countries without postal codes and countries without predefined subdivisions", () => {
    expect(countryRequiresPostalCode("AE")).toBe(false);
    const uae = validateCheckoutForm({
      name: "Aisha Al Mansoori",
      phone: "+971501234567",
      email: "aisha@example.ae",
      country: "AE",
      state: "Dubai",
      city: "Dubai",
      address: "Sheikh Zayed Road",
      pincode: "",
    });
    expect(uae.errors).toEqual({});

    const noSubdivCountry = getAllCountries().find(
      (c) => !countryHasSubdivisions(c.isoCode),
    );
    expect(noSubdivCountry).toBeDefined();
    if (noSubdivCountry) {
      expect(isValidStateForCountry(noSubdivCountry.isoCode, "")).toBe(true);
      expect(isValidStateForCountry(noSubdivCountry.isoCode, "Central")).toBe(true);
    }
  });

  it("populates dynamic cities per country/state and invalidates stale cities on change", () => {
    expect(getCitiesForCountryAndState("IN", "Tamil Nadu")).toContain("Chennai");
    expect(getCitiesForCountryAndState("IN", "Karnataka")).toContain("Bengaluru");
    expect(getCitiesForCountryAndState("US", "California")).toContain("Los Angeles");
    expect(getCitiesForCountryAndState("CA", "Ontario")).toContain("Toronto");
    expect(getCitiesForCountryAndState("AU", "New South Wales")).toContain("Sydney");
    expect(getCitiesForCountryAndState("DE", "Bavaria")).toContain("Munich");

    // Changing state or country invalidates incompatible previously selected cities
    expect(isValidCityForSelection("IN", "Tamil Nadu", "Chennai")).toBe(true);
    expect(isValidCityForSelection("IN", "Karnataka", "Chennai")).toBe(false);
    expect(isValidCityForSelection("US", "California", "Chennai")).toBe(false);

    // Countries/regions without city datasets fall back safely to manual entry
    expect(getCitiesForCountryAndState("AQ", "")).toEqual([]);
    expect(isValidCityForSelection("AQ", "", "McMurdo Station")).toBe(true);
  });
});
