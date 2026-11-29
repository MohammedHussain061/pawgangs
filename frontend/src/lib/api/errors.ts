/**
 * RFC 9457 Problem Details and API Error Parsing.
 *
 * Formats standardized error objects thrown by the FastAPI backend
 * into typed, informative frontend ApiError exceptions.
 */

export interface ValidationParameterError {
  loc?: Array<string | number> | undefined;
  msg?: string | undefined;
  type?: string | undefined;
}

export interface ProblemDetails {
  type?: string | undefined;
  title?: string | undefined;
  status?: number | undefined;
  detail?: string | ValidationParameterError[] | undefined;
  instance?: string | undefined;
  request_id?: string | undefined;
  invalid_parameters?:
    | Array<{
        name?: string | undefined;
        reason?: string | undefined;
        location?: string | undefined;
      }>
    | undefined;
  [key: string]: unknown;
}

export class ApiError extends Error {
  readonly status: number;
  readonly problem?: ProblemDetails | undefined;
  readonly requestId?: string | undefined;
  readonly isNetworkError: boolean;
  readonly isTimeout: boolean;
  readonly isAbort: boolean;
  readonly headers: Record<string, string>;

  constructor(
    message: string,
    options: {
      status?: number | undefined;
      problem?: ProblemDetails | undefined;
      requestId?: string | undefined;
      isNetworkError?: boolean | undefined;
      isTimeout?: boolean | undefined;
      isAbort?: boolean | undefined;
      headers?: Record<string, string> | undefined;
      cause?: unknown;
    } = {},
  ) {
    super(message, { cause: options.cause });
    this.name = "ApiError";
    this.status = options.status ?? 0;
    this.problem = options.problem;
    this.requestId = options.requestId ?? options.problem?.request_id;
    this.isNetworkError = options.isNetworkError ?? false;
    this.isTimeout = options.isTimeout ?? false;
    this.isAbort = options.isAbort ?? false;
    this.headers = options.headers ?? {};

    Object.setPrototypeOf(this, ApiError.prototype);
  }

  get isClientError(): boolean {
    return this.status >= 400 && this.status < 500;
  }

  get isServerError(): boolean {
    return this.status >= 500 && this.status < 600;
  }

  get isUnauthorized(): boolean {
    return this.status === 401;
  }

  get isForbidden(): boolean {
    return this.status === 403;
  }

  get isNotFound(): boolean {
    return this.status === 404;
  }

  get isConflict(): boolean {
    return this.status === 409;
  }

  get isRateLimited(): boolean {
    return this.status === 429;
  }
}

export function parseApiError(response: Response, rawBody: unknown): ApiError {
  const status = response.status;
  const requestId = response.headers.get("X-Request-ID") ?? undefined;

  // Extract response headers as a plain object
  const headers: Record<string, string> = {};
  response.headers.forEach((value, key) => {
    headers[key] = value;
  });

  if (typeof rawBody === "object" && rawBody !== null) {
    const problem = rawBody as ProblemDetails;

    let message = problem.title || `HTTP ${status}`;

    if (typeof problem.detail === "string" && problem.detail.trim().length > 0) {
      message = problem.detail.trim();
    } else if (Array.isArray(problem.detail) && problem.detail.length > 0) {
      // Pydantic validation error array
      const first = problem.detail[0];
      if (first) {
        const field = first.loc && first.loc.length > 1 ? first.loc.slice(1).join(".") : "field";
        message = `${field}: ${first.msg || "Invalid value"}`;
      }
    }

    return new ApiError(message, {
      status,
      problem,
      requestId: requestId ?? problem.request_id,
      headers,
    });
  }

  const message =
    typeof rawBody === "string" && rawBody.trim().length > 0
      ? rawBody.trim()
      : response.statusText || `HTTP error ${status}`;

  return new ApiError(message, { status, requestId, headers });
}
