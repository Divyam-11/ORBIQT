import type { Metadata } from "next";

import ProductsPageClient from "@/components/products/ProductsPageClient";

export const metadata: Metadata = { title: "Products — ORBIQT", description: "Register and manage mission delivery products." };

export default function ProductsPage() {
  return <ProductsPageClient />;
}
