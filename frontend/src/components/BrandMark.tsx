import "../styles/brand.css";

export function BrandMark({ brand = "twiggy", className = "" }: { brand?: "twiggy" | "genie"; className?: string }) {
  return <span className={"brand-asset " + className} aria-hidden="true">
    <img className="brand-asset-default" src={`/brand/${brand}.svg`} alt="" width="64" height="64" />
    <img className="brand-asset-dark" src={`/brand/${brand}-dark.svg`} alt="" width="64" height="64" />
  </span>;
}
