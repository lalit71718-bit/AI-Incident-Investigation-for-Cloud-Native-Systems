"use client";

import { ShopModel } from "./ShopModel";

/** The example shop at the moment when the cause is named, as a picture: nothing in it can be selected. */
export function StillShop() {
  return (
    <div inert aria-hidden="true" className="mx-auto w-full max-w-[720px]">
      <ShopModel damage="broken" selected={null} play={0} onSelect={() => {}}
        roles={{ "api-gateway": "symptom", "order-service": "direct", "payment-service": "cause", "inventory-service": "clear", "db:postgresql": "missing" }} />
    </div>
  );
}
