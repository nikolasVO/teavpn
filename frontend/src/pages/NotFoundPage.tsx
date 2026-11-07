import { Link } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import { Seo } from "@/components/common/Seo";
import { Button } from "@/components/ui/button";

export default function NotFoundPage() {
  return (
    <>
      <Seo title="Страница не найдена" path="/404" description="Такой страницы не существует." noindex />
      <section data-testid="not-found-page" className="relative grid min-h-[78vh] place-items-center pb-10 pt-28">
        <div className="container-x text-center">
          <p className="text-gradient font-display text-[5.5rem] font-extrabold leading-none sm:text-[9rem]">404</p>
          <h1 className="mt-6 text-2xl font-bold sm:text-3xl">Такой страницы нет</h1>
          <p className="mx-auto mt-3 max-w-md text-sm text-muted-foreground sm:text-base">
            Возможно, ссылка устарела или в адресе опечатка. Вернитесь на главную — оттуда доступны все разделы.
          </p>
          <Button asChild size="lg" className="mt-9" data-testid="not-found-home-link">
            <Link to="/">
              <ArrowLeft /> На главную
            </Link>
          </Button>
        </div>
      </section>
    </>
  );
}
