import Link from 'next/link'

import { PrevIcon, NextIcon } from '@/components/ui/Pagination/pagination-icons'

type DirectionLinkProps = {
  href: string
  direction: 'prev' | 'next'
  text: string
}

export const DirectionLink = ({
  href,
  direction,
  text,
}: DirectionLinkProps) => (
  <div className={`govuk-pagination__${direction}`}>
    <Link
      className="govuk-link govuk-pagination__link"
      href={href}
      rel={direction}
    >
      {direction === 'prev' && <PrevIcon />}
      <span className="govuk-pagination__link-title">
        {text}
        <span className="govuk-visually-hidden"> page</span>
      </span>
      {direction === 'next' && <NextIcon />}
    </Link>
  </div>
)

export const PageLink = ({
  page,
  href,
  isCurrent,
}: {
  page: number
  href: string
  isCurrent: boolean
}) => (
  <li
    className={`govuk-pagination__item ${isCurrent ? 'govuk-pagination__item--current' : ''}`}
  >
    <Link
      className="govuk-link govuk-pagination__link"
      href={href}
      aria-label={`Page ${page}`}
    >
      {page}
    </Link>
  </li>
)
