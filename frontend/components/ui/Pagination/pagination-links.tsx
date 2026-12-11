import Image from 'next/image'
import Link from 'next/link'

type DirectionLinkProps = {
  href: string
  direction: 'prev' | 'next'
  text: string
}

const ArrowIcon = ({ variant }: { variant: string }) => (
  <Image
    src={`/pagination-${variant}.svg`}
    alt=""
    width={15}
    height={13}
    aria-hidden
    className={`govuk-pagination__icon govuk-pagination__icon--${variant}`}
  />
)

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
      {direction === 'prev' && <ArrowIcon variant="prev" />}
      <span className="govuk-pagination__link-title">
        {text}
        <span className="govuk-visually-hidden"> page</span>
      </span>
      {direction === 'next' && <ArrowIcon variant="next" />}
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
