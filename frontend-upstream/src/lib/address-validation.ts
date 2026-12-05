import {
  City,
  Country,
  State,
  type ICity,
  type ICountry,
  type IState,
} from "country-state-city";
import { parsePhoneNumberFromString, type CountryCode } from "libphonenumber-js";
import {
  postcodeValidator,
  postcodeValidatorExistsForCountry,
} from "postcode-validator";

export interface CountryOption {
  isoCode: string;
  name: string;
  phonecode: string;
}

export interface SubdivisionOption {
  isoCode: string;
  name: string;
}

export interface InternationalAddressForm {
  name: string;
  phone: string;
  email: string;
  country: string;
  state: string;
  city: string;
  address: string;
  addressLine2?: string | undefined;
  pincode: string;
}

export type CheckoutFieldId =
  | "name"
  | "phone"
  | "email"
  | "country"
  | "state"
  | "city"
  | "address"
  | "addressLine2"
  | "pincode";

const REGION_LABEL_BY_COUNTRY: Record<string, string> = {
  AE: "Emirate",
  AU: "State / Territory",
  BE: "Province / Region",
  BR: "State",
  CA: "Province / Territory",
  CH: "Canton",
  DE: "State",
  ES: "Province / Autonomous Community",
  FR: "Region",
  GB: "County / Nation",
  IN: "State",
  IT: "Province / Region",
  JP: "Prefecture",
  MX: "State",
  MY: "State",
  NL: "Province",
  NZ: "Region",
  US: "State",
  ZA: "Province",
};

const POSTAL_LABEL_BY_COUNTRY: Record<string, string> = {
  AU: "Postcode",
  CA: "Postal code",
  DE: "Postal code (PLZ)",
  GB: "Postcode",
  IN: "PIN code",
  US: "ZIP code",
};

const POSTAL_PLACEHOLDER_BY_COUNTRY: Record<string, string> = {
  AU: "2000",
  CA: "M5V 2T6",
  DE: "10115",
  GB: "SW1A 1AA",
  IN: "560001",
  US: "94105",
};

let cachedCountries: CountryOption[] | null = null;

export function getAllCountries(): CountryOption[] {
  if (!cachedCountries) {
    cachedCountries = Country.getAllCountries()
      .map((c: ICountry) => ({
        isoCode: c.isoCode,
        name: c.name,
        phonecode: c.phonecode.startsWith("+") ? c.phonecode : `+${c.phonecode}`,
      }))
      .sort((a, b) => a.name.localeCompare(b.name));
  }
  return cachedCountries;
}

export function getCountryByIso(isoCode: string): CountryOption | undefined {
  const upper = isoCode.trim().toUpperCase();
  return getAllCountries().find((c) => c.isoCode === upper);
}

export function getStatesForCountry(countryCode: string): SubdivisionOption[] {
  const upper = countryCode.trim().toUpperCase();
  if (!upper) return [];
  return State.getStatesOfCountry(upper)
    .map((s: IState) => ({
      isoCode: s.isoCode,
      name: s.name,
    }))
    .sort((a, b) => a.name.localeCompare(b.name));
}

export function countryHasSubdivisions(countryCode: string): boolean {
  return getStatesForCountry(countryCode).length > 0;
}

export function isValidStateForCountry(
  countryCode: string,
  stateValue: string,
): boolean {
  const states = getStatesForCountry(countryCode);
  if (states.length === 0) return true;
  const normalized = stateValue.trim().toLowerCase();
  if (!normalized) return false;
  return states.some(
    (s) =>
      s.name.toLowerCase() === normalized ||
      s.isoCode.toLowerCase() === normalized,
  );
}

export function getCitiesForCountryAndState(
  countryCode: string,
  stateValue?: string,
): string[] {
  const upperCountry = countryCode.trim().toUpperCase();
  if (!upperCountry) return [];

  let rawCities: ICity[] = [];
  const states = getStatesForCountry(upperCountry);
  if (states.length > 0 && stateValue && stateValue.trim()) {
    const normalizedState = stateValue.trim().toLowerCase();
    const matchedState = states.find(
      (s) =>
        s.name.toLowerCase() === normalizedState ||
        s.isoCode.toLowerCase() === normalizedState,
    );
    if (matchedState) {
      rawCities = City.getCitiesOfState(upperCountry, matchedState.isoCode);
    }
  } else if (states.length === 0) {
    rawCities = City.getCitiesOfCountry(upperCountry) ?? [];
  }

  const seen = new Set<string>();
  const unique: string[] = [];
  for (const c of rawCities) {
    const name = c.name.trim();
    if (!name) continue;
    const key = name.toLowerCase();
    if (!seen.has(key)) {
      seen.add(key);
      unique.push(name);
    }
  }
  return unique.sort((a, b) => a.localeCompare(b));
}

export function isValidCityForSelection(
  countryCode: string,
  stateValue: string,
  cityValue: string,
): boolean {
  const trimmedCity = cityValue.trim().toLowerCase();
  if (!trimmedCity) return false;
  const cities = getCitiesForCountryAndState(countryCode, stateValue);
  if (cities.length === 0) return true;
  return cities.some((c) => c.toLowerCase() === trimmedCity);
}

export function getRegionLabel(countryCode: string): string {
  const upper = countryCode.trim().toUpperCase();
  return REGION_LABEL_BY_COUNTRY[upper] ?? "State / Province / Region";
}

export function countryRequiresPostalCode(countryCode: string): boolean {
  const upper = countryCode.trim().toUpperCase();
  if (!upper) return true;
  return postcodeValidatorExistsForCountry(upper);
}

export function getPostalLabel(countryCode: string): string {
  const upper = countryCode.trim().toUpperCase();
  if (!countryRequiresPostalCode(upper)) {
    return "Postal code (optional)";
  }
  return POSTAL_LABEL_BY_COUNTRY[upper] ?? "Postal / ZIP code";
}

export function getPostalPlaceholder(countryCode: string): string {
  const upper = countryCode.trim().toUpperCase();
  if (!countryRequiresPostalCode(upper)) {
    return "Not required for this country";
  }
  return POSTAL_PLACEHOLDER_BY_COUNTRY[upper] ?? "Postal code";
}

export function validatePostalCode(
  postalCode: string,
  countryCode: string,
): string | null {
  const trimmed = postalCode.trim();
  const upper = countryCode.trim().toUpperCase();
  const required = countryRequiresPostalCode(upper);

  if (!trimmed) {
    return required ? `Enter a valid ${getPostalLabel(upper).toLowerCase()}.` : null;
  }

  if (!required) {
    return null;
  }

  if (!postcodeValidator(trimmed, upper)) {
    if (upper === "IN") return "Enter a valid 6-digit PIN code (e.g. 560001).";
    if (upper === "US") return "Enter a valid US ZIP code (e.g. 94105 or 94105-1234).";
    if (upper === "CA") return "Enter a valid Canadian postal code (e.g. M5V 2T6).";
    if (upper === "GB") return "Enter a valid UK postcode (e.g. SW1A 1AA).";
    if (upper === "DE") return "Enter a valid 5-digit German postal code (e.g. 10115).";
    return `Enter a valid postal code for ${getCountryByIso(upper)?.name ?? upper}.`;
  }

  return null;
}

export function validateAndNormalizePhone(
  phone: string,
  countryCode: string,
): { valid: true; normalized: string } | { valid: false; error: string } {
  const trimmed = phone.trim();
  if (!trimmed) {
    return { valid: false, error: "Enter your phone number." };
  }
  if (/[a-zA-Z]/.test(trimmed)) {
    return {
      valid: false,
      error: "Phone number cannot contain letters.",
    };
  }

  const upper = countryCode.trim().toUpperCase() as CountryCode;
  const parsed = parsePhoneNumberFromString(trimmed, upper);
  if (!parsed || !parsed.isValid()) {
    const countryName = getCountryByIso(upper)?.name ?? upper;
    return {
      valid: false,
      error: `Enter a valid phone number for ${countryName} (include country code if international).`,
    };
  }

  return { valid: true, normalized: parsed.number };
}

export function validateCheckoutForm(
  values: InternationalAddressForm,
): {
  errors: Partial<Record<CheckoutFieldId, string>>;
  normalizedPhone: string | null;
} {
  const errors: Partial<Record<CheckoutFieldId, string>> = {};

  const trimmedName = values.name.trim();
  if (trimmedName.length < 2) {
    errors.name = "Enter your full name (at least 2 characters).";
  }

  const phoneResult = validateAndNormalizePhone(values.phone, values.country);
  let normalizedPhone: string | null = null;
  if (!phoneResult.valid) {
    errors.phone = phoneResult.error;
  } else {
    normalizedPhone = phoneResult.normalized;
  }

  const trimmedEmail = values.email.trim();
  if (!trimmedEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmedEmail)) {
    errors.email = "Enter a valid email address.";
  }

  const upperCountry = values.country.trim().toUpperCase();
  if (!upperCountry || !getCountryByIso(upperCountry)) {
    errors.country = "Select a valid country.";
  }

  const hasSubdivisions = countryHasSubdivisions(upperCountry);
  const trimmedState = values.state.trim();
  if (hasSubdivisions) {
    if (!trimmedState || !isValidStateForCountry(upperCountry, trimmedState)) {
      errors.state = `Select a valid ${getRegionLabel(upperCountry).toLowerCase()}.`;
    }
  }

  if (values.city.trim().length < 2) {
    errors.city = "Enter your city.";
  }

  if (values.address.trim().length < 3) {
    errors.address = "Enter your street address.";
  }

  const postalError = validatePostalCode(values.pincode, upperCountry);
  if (postalError) {
    errors.pincode = postalError;
  }

  return { errors, normalizedPhone };
}
