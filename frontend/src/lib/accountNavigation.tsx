import { forwardRef } from "react";
import { Link, useLocation, type LinkProps } from "react-router-dom";

/** Keep shared account screens inside the authenticated Mini App shell. */
export function accountDestination(to: LinkProps["to"], mini: boolean): LinkProps["to"] {
  if (!mini) return to;
  if (typeof to !== "string") return { ...to, pathname: miniPath(to.pathname || "") };
  return miniPath(to);
}
function miniPath(path: string): string {
  const pairs = [
    ["/dashboard/subscriptions", "/tg/subscriptions"], ["/dashboard/devices", "/tg/devices"],
    ["/dashboard/routers", "/tg/routers"], ["/dashboard/payments", "/tg/history"],
    ["/dashboard/servers", "/tg/servers"], ["/dashboard/settings", "/tg/profile"],
    ["/dashboard/support", "/tg/support"], ["/dashboard", "/tg"],
    ["/purchase", "/tg/purchase"], ["/checkout/success", "/tg/ready"], ["/checkout", "/tg/checkout"],
    ["/tariffs", "/tg/buy"], ["/shop", "/tg/shop"],
    ["/routers", "/tg/router-catalog"], ["/apps", "/tg/apps"], ["/connect", "/tg/connect"], ["/help", "/tg/help"],
  ];
  for (const [from, into] of pairs) {
    if (path === from || path.startsWith(from + "/") || path.startsWith(from + "?") || path.startsWith(from + "#")) return into + path.slice(from.length);
  }
  return path;
}
export const AccountLink = forwardRef<HTMLAnchorElement, LinkProps>(function AccountLink({ to, ...props }, ref) {
  const mini = useLocation().pathname.startsWith("/tg");
  return <Link ref={ref} to={accountDestination(to, mini)} {...props} />;
});
