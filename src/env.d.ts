/// <reference types="astro/client" />

/**
 * Pagefind's browser entry point only exists after `pagefind --site dist` has
 * run, so it cannot be resolved as a module at type-check time. Search imports
 * it through a variable and this ambient declaration describes the shape used.
 */
interface PagefindResultData {
  url: string;
  excerpt: string;
  meta?: Record<string, string>;
  filters?: Record<string, string[]>;
}

interface PagefindSearchResponse {
  results: Array<{ data: () => Promise<PagefindResultData> }>;
}

interface PagefindApi {
  options: (options: { excerptLength?: number }) => Promise<void>;
  search: (query: string) => Promise<PagefindSearchResponse>;
}
