import {
  DirectionLink,
  PageLink,
} from '@/components/ui/Pagination/pagination-links'

const PAGES_TO_SHOW = 5

const getPageNumbers = (
  currentPage: number,
  totalPages: number,
  pagesToShow: number
): number[] => {
  const count = Math.min(pagesToShow, totalPages)
  const start = Math.min(
    Math.max(1, currentPage - Math.floor(pagesToShow / 2)),
    totalPages - count + 1
  )
  return Array.from({ length: count }, (_, i) => start + i)
}

export type PaginationProps = {
  currentPage: number
  totalPages: number
  pagesToShow?: number
  buildHref: (page: number) => string
}

export function Pagination({
  currentPage,
  totalPages,
  buildHref,
  pagesToShow = PAGES_TO_SHOW,
}: PaginationProps) {
  if (totalPages <= 1) return null

  const showPrev = currentPage > 1
  const showNext = currentPage < totalPages
  const pageNumbers = getPageNumbers(currentPage, totalPages, pagesToShow)

  return (
    <nav
      className="govuk-pagination sm:flex sm:justify-center"
      aria-label="Pagination"
    >
      {showPrev && (
        <DirectionLink
          href={buildHref(currentPage - 1)}
          direction="prev"
          text="Previous"
        />
      )}
      <ul className="govuk-pagination__list">
        {pageNumbers.map((page) => (
          <PageLink
            key={page}
            page={page}
            href={buildHref(page)}
            isCurrent={page === currentPage}
          />
        ))}
      </ul>
      {showNext && (
        <DirectionLink
          href={buildHref(currentPage + 1)}
          direction="next"
          text="Next"
        />
      )}
    </nav>
  )
}
