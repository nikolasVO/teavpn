import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { FAQ_ITEMS } from "@/content/faq";

export function FaqAccordion() {
  return (
    <Accordion type="single" collapsible data-testid="faq-accordion" className="glass rounded-3xl px-5 sm:px-8">
      {FAQ_ITEMS.map((item, i) => (
        <AccordionItem key={item.q} value={`faq-${i}`} data-testid={`faq-item-${i}`} className="border-b border-border/60 last:border-0">
          <AccordionTrigger data-testid={`faq-trigger-${i}`} className="text-sm sm:text-base">
            {item.q}
          </AccordionTrigger>
          <AccordionContent data-testid={`faq-content-${i}`}>{item.a}</AccordionContent>
        </AccordionItem>
      ))}
    </Accordion>
  );
}
