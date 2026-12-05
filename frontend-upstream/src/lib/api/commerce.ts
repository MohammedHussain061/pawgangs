/**
 * Storefront Catalog, Cart & Orders API service.
 * Note: Payment processing remains disabled when COMMERCE_CHECKOUT_ENABLED=false on backend.
 */

import { apiClient, type ApiClient } from "./client";

export interface ProductVariant {
  id: string;
  sku: string;
  size: string;
  colour: string;
  price_minor_units: number;
  currency: string;
  inventory_tracking_enabled: boolean;
  stock_quantity: number | null;
  in_stock: boolean;
  is_active: boolean;
}

export interface ProductSummary {
  id: string;
  slug: string;
  name: string;
  tagline: string | null;
  description: string;
  category: string;
  image_url: string | null;
  gallery_urls: string[];
  highlights: string[];
  available_sizes: string[];
  available_colours: string[];
  min_price_minor_units: number;
  currency: string;
  variants: ProductVariant[];
}

export interface ProductListResponse {
  items: ProductSummary[];
  total: number;
  limit: number;
  offset: number;
}

export interface ProductDetailResponse {
  id: string;
  slug: string;
  name: string;
  tagline: string | null;
  description: string;
  category: string;
  image_url: string | null;
  gallery_urls: string[];
  highlights: string[];
  available_sizes: string[];
  available_colours: string[];
  variants: ProductVariant[];
}

export interface CartItem {
  id: string;
  product_variant_id: string;
  product_id: string;
  product_slug: string;
  product_name: string;
  product_image_url: string | null;
  sku: string;
  size: string;
  colour: string;
  quantity: number;
  unit_price_minor_units: number;
  line_total_minor_units: number;
  currency: string;
  in_stock: boolean;
}

export interface CartResponse {
  id: string;
  status: string;
  currency: string;
  item_count: number;
  subtotal_minor_units: number;
  items: CartItem[];
  updated_at: string;
}

export interface OrderItem {
  id: string;
  product_id: string | null;
  product_variant_id: string | null;
  product_name_snapshot: string;
  sku_snapshot: string;
  selected_size: string;
  selected_colour: string;
  quantity: number;
  unit_price_minor_units: number;
  total_minor_units: number;
}

export interface PaymentRecord {
  id: string;
  order_id: string;
  provider: string;
  provider_payment_id: string | null;
  provider_order_id: string | null;
  amount_minor_units: number;
  currency: string;
  payment_status: string;
  failure_reason_code: string | null;
  created_at: string;
  updated_at: string;
}

export interface OrderResponse {
  id: string;
  order_number: string;
  order_status: string;
  payment_status: string;
  subtotal_minor_units: number;
  shipping_minor_units: number;
  discount_minor_units: number;
  tax_minor_units: number;
  total_minor_units: number;
  currency: string;
  shipping_address_snapshot: Record<string, unknown>;
  tax_inclusive?: boolean | null;
  items: OrderItem[];
  payments?: PaymentRecord[];
  created_at: string;
  updated_at: string;
}

export interface CommerceConfigResponse {
  checkout_enabled: boolean;
  payment_mode: "disabled" | "mock" | "razorpay" | "fake_test";
  currency: string;
  shipping_minor_units: number | null;
  tax_basis_points: number | null;
  tax_inclusive: boolean;
  supported_methods: Array<"upi" | "card" | "netbanking" | "wallet">;
}

export interface ShippingAddressInput {
  full_name: string;
  phone: string;
  email?: string | null;
  address_line1: string;
  address_line2?: string | null;
  city: string;
  state: string;
  postal_code: string;
  country?: string;
}

export interface DirectOrderItemInput {
  product_variant_id?: string;
  slug?: string;
  size?: string;
  quantity: number;
}

export interface OrderCreateInput {
  shipping_address: ShippingAddressInput;
  idempotency_key: string;
  payment_preference?: "upi" | "card" | "netbanking" | "wallet";
  items?: DirectOrderItemInput[];
}

export interface PaymentInitiateResponse {
  payment: PaymentRecord;
  provider_checkout_payload: {
    provider: string;
    is_test_payment?: boolean;
    key_id?: string;
    provider_order_id: string;
    order_number?: string;
    amount_minor_units: number;
    currency: string;
  };
}

export interface PaymentVerifyInput {
  provider_order_id: string;
  provider_payment_id: string;
  signature?: string;
  mock_outcome?: "success" | "failed" | "cancelled";
}

export interface PaymentVerifyResponse {
  verified: boolean;
  is_test_payment: boolean;
  order: OrderResponse;
  payment: PaymentRecord;
}

export interface OrderListResponse {
  items: OrderResponse[];
  total: number;
  limit: number;
  offset: number;
}

export const PRODUCTS_QUERY_KEY = ["products"] as const;
export const CART_QUERY_KEY = ["cart"] as const;
export const ORDERS_QUERY_KEY = ["orders"] as const;

export function formatMinorCurrency(minorUnits: number, currency = "INR"): string {
  const major = Math.round(minorUnits / 100);
  if (currency.toUpperCase() === "INR") {
    return `₹${major.toLocaleString("en-IN")}`;
  }
  return `${currency.toUpperCase()} ${major.toLocaleString("en-US")}`;
}

export async function listProducts(
  params?: { category?: string; limit?: number; offset?: number },
  client: ApiClient = apiClient,
): Promise<ProductListResponse> {
  return client.get<ProductListResponse>("/products", { params });
}

export async function getProduct(
  slug: string,
  client: ApiClient = apiClient,
): Promise<ProductDetailResponse> {
  return client.get<ProductDetailResponse>(`/products/${encodeURIComponent(slug)}`);
}

export async function getCart(client: ApiClient = apiClient): Promise<CartResponse> {
  return client.get<CartResponse>("/cart");
}

export async function addCartItem(
  productVariantId: string,
  quantity = 1,
  client: ApiClient = apiClient,
): Promise<CartResponse> {
  return client.post<CartResponse>("/cart/items", {
    product_variant_id: productVariantId,
    quantity,
  });
}

export async function updateCartItem(
  itemId: string,
  quantity: number,
  client: ApiClient = apiClient,
): Promise<CartResponse> {
  return client.patch<CartResponse>(`/cart/items/${encodeURIComponent(itemId)}`, { quantity });
}

export async function removeCartItem(
  itemId: string,
  client: ApiClient = apiClient,
): Promise<CartResponse> {
  return client.delete<CartResponse>(`/cart/items/${encodeURIComponent(itemId)}`);
}

export async function clearCart(client: ApiClient = apiClient): Promise<CartResponse> {
  return client.delete<CartResponse>("/cart");
}

export async function listOrders(
  params?: {
    limit?: number;
    offset?: number;
    order_status?: string;
    payment_status?: string;
    created_after?: string;
    created_before?: string;
  },
  client: ApiClient = apiClient,
): Promise<OrderListResponse> {
  return client.get<OrderListResponse>("/orders", { params });
}

export async function getOrder(
  orderId: string,
  client: ApiClient = apiClient,
): Promise<OrderResponse> {
  return client.get<OrderResponse>(`/orders/${encodeURIComponent(orderId)}`);
}

export async function getCommerceConfig(
  client: ApiClient = apiClient,
): Promise<CommerceConfigResponse> {
  return client.get<CommerceConfigResponse>("/commerce/config");
}

export async function createOrder(
  data: OrderCreateInput,
  client: ApiClient = apiClient,
): Promise<OrderResponse> {
  return client.post<OrderResponse>("/orders", data);
}

export async function initiateOrderPayment(
  orderId: string,
  idempotencyKey: string,
  client: ApiClient = apiClient,
): Promise<PaymentInitiateResponse> {
  return client.post<PaymentInitiateResponse>(
    `/orders/${encodeURIComponent(orderId)}/payments`,
    { idempotency_key: idempotencyKey },
  );
}

export async function verifyOrderPayment(
  orderId: string,
  data: PaymentVerifyInput,
  client: ApiClient = apiClient,
): Promise<PaymentVerifyResponse> {
  return client.post<PaymentVerifyResponse>(
    `/orders/${encodeURIComponent(orderId)}/payments/verify`,
    data,
  );
}