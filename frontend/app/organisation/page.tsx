'use client'

import {
  getMyOrganisationsUsersMeOrganisationsGetOptions,
  getMyOrganisationsUsersMeOrganisationsGetQueryKey,
  listTranscriptionsTranscriptionsGetQueryKey,
  updateOrgOrganisationsOrgIdPatchMutation,
} from '@/lib/client/@tanstack/react-query.gen'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { notFound } from 'next/navigation'
import { Loader2 } from 'lucide-react'
import Link from 'next/link'
import { OrgMembers } from '@/app/organisation/org-members'
import { useGovukModule } from '@/hooks/use-govuk-module'
import { Suspense, useRef, useState } from 'react'
import { useForm } from 'react-hook-form'
import { toast } from 'sonner'

type OrgForm = {
  name: string
  dataRetention: 'none' | `${number}`
}

export default function OrganisationPage() {
  const { data: organisations, isLoading } = useQuery({
    ...getMyOrganisationsUsersMeOrganisationsGetOptions(),
  })
  const organisation = organisations?.orgs ? organisations.orgs[0] : null
  const [isEditing, setIsEditing] = useState(false)

  const form = useForm<OrgForm>()
  const radiosRef = useRef<HTMLDivElement>(null)
  useGovukModule(radiosRef, 'Radios')

  const queryClient = useQueryClient()
  const { mutateAsync: updateOrg, isPending: isSaving } = useMutation(
    updateOrgOrganisationsOrgIdPatchMutation()
  )

  const resetToOrganisation = () => {
    if (!organisation) return
    form.reset({
      name: organisation.name,
      dataRetention: organisation.data_retention_days
        ? `${organisation.data_retention_days}`
        : 'none',
    })
  }

  const startEditing = () => {
    resetToOrganisation()
    setIsEditing(true)
  }

  const handleSave = form.handleSubmit(async (data) => {
    if (!organisation) return
    try {
      await updateOrg({
        path: { org_id: organisation.id },
        body: {
          name: data.name.trim(),
          data_retention_days:
            data.dataRetention === 'none' ? null : Number(data.dataRetention),
        },
      })
      await queryClient.invalidateQueries({
        queryKey: getMyOrganisationsUsersMeOrganisationsGetQueryKey(),
      })
      // Retention changes affect which transcriptions show as expiring.
      await queryClient.invalidateQueries({
        queryKey: listTranscriptionsTranscriptionsGetQueryKey(),
      })
      toast.success('Changes saved!', { position: 'top-center' })
      setIsEditing(false)
    } catch {
      // keep edit mode open so changes are not lost
      toast.error('Could not save changes. Try again.')
    }
  })

  if (isLoading) {
    return (
      <div className="govuk-width-container govuk-main-wrapper">
        <div className="govuk-grid-row">
          <div className="govuk-grid-column-full">
            <p className="govuk-body">
              <Loader2 className="animate-spin" /> Loading...
            </p>
          </div>
        </div>
      </div>
    )
  }

  if (!organisation?.roles.includes('permissions_admin')) {
    notFound()
  }

  return (
    <div className="flex min-h-full flex-col">
      <div className="govuk-!-padding-top-4 shrink-0 border-b border-(--govuk-border-colour) bg-white">
        <div className="govuk-width-container flex justify-end">
          <div className="govuk-button-group govuk-!-margin-bottom-0">
            {isEditing ? (
              <>
                <button
                  className="govuk-button govuk-button--secondary"
                  onClick={() => setIsEditing(false)}
                >
                  Discard
                </button>
                <button
                  className="govuk-button"
                  onClick={handleSave}
                  disabled={isSaving}
                >
                  Save
                </button>
              </>
            ) : (
              <button className="govuk-button" onClick={startEditing}>
                Edit organisation settings
              </button>
            )}
          </div>
        </div>
      </div>
      <div className={`flex-1 ${isEditing ? 'bg-[#f3f3f3]' : ''}`}>
        <div className="govuk-width-container govuk-main-wrapper">
          <div className="govuk-grid-row">
            <div className="govuk-grid-column-two-thirds-from-desktop">
              <h1 className="govuk-heading-l" id="organisation-settings-title">
                Your organisation
              </h1>
            </div>
          </div>
          {isEditing ? (
            <div className="govuk-grid-row">
              <div className="govuk-grid-column-two-thirds-from-desktop">
                <form onSubmit={handleSave}>
                  <div
                    className={`govuk-form-group ${form.formState.errors.name ? 'govuk-form-group--error' : ''}`}
                  >
                    <label
                      className="govuk-label govuk-label--s"
                      htmlFor="name"
                    >
                      Name
                    </label>
                    {form.formState.errors.name && (
                      <p className="govuk-error-message" id="name-error">
                        <span className="govuk-visually-hidden">Error:</span>{' '}
                        {form.formState.errors.name.message}
                      </p>
                    )}
                    <input
                      id="name"
                      className={`govuk-input bg-white ${form.formState.errors.name ? 'govuk-input--error' : ''}`}
                      type="text"
                      maxLength={255}
                      aria-invalid={
                        form.formState.errors.name ? true : undefined
                      }
                      aria-describedby={
                        form.formState.errors.name ? 'name-error' : undefined
                      }
                      {...form.register('name', { required: 'Enter a name' })}
                    />
                  </div>

                  <div className="govuk-form-group">
                    <p className="govuk-label govuk-label--s govuk-!-margin-bottom-1">
                      Data retention period
                    </p>
                    <fieldset
                      className="govuk-fieldset"
                      aria-describedby="dataRetention-hint"
                    >
                      <div id="dataRetention-hint" className="govuk-hint">
                        After this period the transcriptions, minutes and audio
                        recording will be permanently deleted for all members of{' '}
                        {organisation?.name}. Individual members can set shorter
                        retention periods for their own data in their profile
                        settings.
                      </div>
                      <div
                        ref={radiosRef}
                        className="govuk-radios govuk-radios--small"
                        data-module="govuk-radios"
                      >
                        <div className="govuk-radios__item">
                          <input
                            className="govuk-radios__input"
                            id="no-organisation-limit"
                            type="radio"
                            value="none"
                            {...form.register('dataRetention')}
                          />
                          <label
                            className="govuk-label govuk-radios__label before:bg-white!"
                            htmlFor="no-organisation-limit"
                          >
                            No organisation limit
                          </label>
                        </div>
                        <div className="govuk-radios__item">
                          <input
                            className="govuk-radios__input"
                            id="one-day"
                            type="radio"
                            value="1"
                            {...form.register('dataRetention')}
                          />
                          <label
                            className="govuk-label govuk-radios__label before:bg-white!"
                            htmlFor="one-day"
                          >
                            1 day
                          </label>
                        </div>
                        <div className="govuk-radios__item">
                          <input
                            className="govuk-radios__input"
                            id="seven-days"
                            type="radio"
                            value="7"
                            {...form.register('dataRetention')}
                          />
                          <label
                            className="govuk-label govuk-radios__label before:bg-white!"
                            htmlFor="seven-days"
                          >
                            7 days
                          </label>
                        </div>
                        <div className="govuk-radios__item">
                          <input
                            className="govuk-radios__input"
                            id="thirty-days"
                            type="radio"
                            value="30"
                            {...form.register('dataRetention')}
                          />
                          <label
                            className="govuk-label govuk-radios__label before:bg-white!"
                            htmlFor="thirty-days"
                          >
                            30 days
                          </label>
                        </div>
                        <div className="govuk-radios__item">
                          <input
                            className="govuk-radios__input"
                            id="ninety-days"
                            type="radio"
                            value="90"
                            {...form.register('dataRetention')}
                          />
                          <label
                            className="govuk-label govuk-radios__label before:bg-white!"
                            htmlFor="ninety-days"
                          >
                            90 days
                          </label>
                        </div>
                      </div>
                    </fieldset>
                  </div>
                </form>
              </div>
            </div>
          ) : (
            <>
              <div className="govuk-grid-row">
                <div className="govuk-grid-column-two-thirds-from-desktop">
                  <div className="flex items-center gap-2">
                    <p className="govuk-body govuk-!-margin-bottom-0">
                      Your role:
                    </p>
                    <ul className="flex gap-2">
                      <li>
                        <span className="govuk-tag govuk-tag--grey">Admin</span>
                      </li>
                    </ul>
                  </div>
                  <table
                    className="govuk-table govuk-table--subtle govuk-!-margin-top-4"
                    aria-labelledby="organisation-settings-title"
                  >
                    <tbody className="govuk-table__body">
                      <tr className="govuk-table__row">
                        <th
                          scope="row"
                          className="govuk-table__header align-middle!"
                        >
                          Name
                        </th>
                        <td className="govuk-table__cell">
                          {organisation.name}
                        </td>
                      </tr>
                      <tr className="govuk-table__row">
                        <th
                          scope="row"
                          className="govuk-table__header align-middle!"
                        >
                          Data retention policy
                        </th>
                        <td className="govuk-table__cell break-all">
                          {organisation.data_retention_days
                            ? `
                              Members transcriptions will be deleted after at most ${organisation.data_retention_days} day${organisation.data_retention_days > 1 ? 's' : ''}`
                            : 'Members can set their own data retention limits'}
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
              <div className="govuk-!-margin-top-9">
                <Suspense fallback={<div>Loading...</div>}>
                  <OrgMembers orgId={organisation.id} />
                </Suspense>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
