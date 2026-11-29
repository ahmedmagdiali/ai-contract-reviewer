"use client"

import * as React from "react"
import { cn } from "cn"
import { Progress as ProgressPrimitive } from "radix-ui"

function Progress({
  className,
  value,
  ...props
}: React.ComponentProps<typeof ProgressPrimitive.Root>) {
  return (
    <ProgressPrimitive.Root
      data-slot="progress"
      className={cn(
        "relative flex h-1 w-full items-center overflow-x-hidden rounded-full bg-muted",
        className
      )}
      {...props}
    >
      <ProgressPrimitive.Indicator
        data-slot="progress-indicator"
        className="size-full flex-1 origin-left bg-primary transition-transform rtl:origin-right"
        // scaleX keeps the bar growing from the inline start in both LTR and RTL.
        style={{ transform: `scaleX(${(value || 0) / 100})` }}
      />
    </ProgressPrimitive.Root>
  )
}

export { Progress }
