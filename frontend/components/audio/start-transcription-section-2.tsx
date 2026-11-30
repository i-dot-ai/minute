'use client'

import { TranscriptionForm } from '@/components/audio/types'
import { OrgSelect } from '@/components/organisations/org-select'
import { useAuthz } from '@/hooks/use-authz'
import { TemplateMetadata, TemplateResponse } from '@/lib/client'
import type { Permission } from '@/lib/client/types.gen'
import {
  getTemplatesTemplatesGetOptions,
  getTemplatesTemplatesGetQueryKey,
  getUserTemplatesUserTemplatesGetOptions,
  getUserTemplatesUserTemplatesGetQueryKey,
  updateDefaultTemplateUsersDefaultTemplatePatchMutation,
} from '@/lib/client/@tanstack/react-query.gen'
import { FeatureFlags } from '@/lib/feature-flags'
import { useFeatureFlagEnabled } from 'posthog-js/react'
import { Template } from '@/types/templates'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { useFormContext } from 'react-hook-form'
import { toast } from 'sonner'
import { MeetingTimeField } from './meeting-time-field'

function toFormTemplate(
  template: TemplateResponse | TemplateMetadata,
  isUserTemplate: boolean
): Template {
  if (isUserTemplate) {
    const userTemplate = template as TemplateResponse
    return {
      id: userTemplate.id,
      name: userTemplate.name,
      description: userTemplate.description,
      agenda_usage: 'not_used',
    }
  }
  const defaultTemplate = template as TemplateMetadata
  return {
    id: null,
    name: defaultTemplate.name,
    description: defaultTemplate.description,
    agenda_usage: defaultTemplate.agenda_usage,
  }
}

function getOptionValue(
  template: TemplateResponse | TemplateMetadata,
  isUserTemplate: boolean
): string {
  if (isUserTemplate) {
    return `user:${(template as TemplateResponse).id}`
  }
  return `default:${(template as TemplateMetadata).name}`
}

function resolveTemplate(
  template: Template | string,
  userTemplates: TemplateResponse[],
  defaultTemplates: TemplateMetadata[]
): Template {
  if (typeof template !== 'string') {
    return template
  }
  const userMatch = userTemplates.find((t) => t.name === template)
  if (userMatch) {
    return toFormTemplate(userMatch, true)
  }
  const defaultMatch = defaultTemplates.find((t) => t.name === template)
  if (defaultMatch) {
    return toFormTemplate(defaultMatch, false)
  }
  return {
    id: null,
    name: template,
    description: '',
    agenda_usage: 'optional',
  }
}

function getSelectedOptionValue(
  template: Template,
  userTemplates: TemplateResponse[],
  defaultTemplates: TemplateMetadata[]
): string {
  if (template.id) {
    return `user:${template.id}`
  }
  if (defaultTemplates.some((t) => t.name === template.name)) {
    return `default:${template.name}`
  }
  const userMatch = userTemplates.find((t) => t.name === template.name)
  if (userMatch) {
    return `user:${userMatch.id}`
  }
  return `default:${template.name}`
}

export const StartTranscriptionSection = ({
  showMeetingDate = false,
}: {
  showMeetingDate?: boolean
}) => {
  const form = useFormContext<TranscriptionForm>()
  const queryClient = useQueryClient()
  const selectedTemplate = form.watch('template')
  const { orgs, isLoading: isLoadingAuthz } = useAuthz()
  const selectedOrgId = form.watch('orgId') ?? ''
  const { data: defaultTemplates = [] } = useQuery(
    getTemplatesTemplatesGetOptions()
  )
  const { data: userTemplates = [] } = useQuery(
    getUserTemplatesUserTemplatesGetOptions()
  )
  const showWelshLanguageOption = useFeatureFlagEnabled(
    FeatureFlags.WelshLanguageOption
  )

  const { mutate: setDefault, isPending: isSettingDefault } = useMutation({
    ...updateDefaultTemplateUsersDefaultTemplatePatchMutation(),
    onSuccess: () => {
      toast.success('Set as default template')
      queryClient.invalidateQueries({
        queryKey: getTemplatesTemplatesGetQueryKey(),
      })
      queryClient.invalidateQueries({
        queryKey: getUserTemplatesUserTemplatesGetQueryKey(),
      })
    },
  })

  const handleTemplateChange = (optionValue: string) => {
    if (optionValue.startsWith('user:')) {
      const id = optionValue.slice('user:'.length)
      const match = userTemplates.find((t) => t.id === id)
      if (!match) return
      const formTemplate = toFormTemplate(match, true)
      form.setValue('template', formTemplate)
      if (formTemplate.agenda_usage === 'not_used') {
        form.setValue('agenda', '')
      }
      return
    }

    if (optionValue.startsWith('default:')) {
      const name = optionValue.slice('default:'.length)
      const match = defaultTemplates.find((t) => t.name === name)
      if (!match) return
      const formTemplate = toFormTemplate(match, false)
      form.setValue('template', formTemplate)
      if (formTemplate.agenda_usage === 'not_used') {
        form.setValue('agenda', '')
      }
    }
  }

  const resolvedTemplate = resolveTemplate(
    selectedTemplate,
    userTemplates,
    defaultTemplates
  )

  useEffect(() => {
    if (typeof selectedTemplate !== 'string') {
      return
    }
    const userMatch = userTemplates.find((t) => t.name === selectedTemplate)
    if (userMatch) {
      form.setValue('template', toFormTemplate(userMatch, true))
      return
    }
    const defaultMatch = defaultTemplates.find(
      (t) => t.name === selectedTemplate
    )
    if (defaultMatch) {
      form.setValue('template', toFormTemplate(defaultMatch, false))
    }
  }, [defaultTemplates, form, selectedTemplate, userTemplates])

  const selectedOptionValue = getSelectedOptionValue(
    resolvedTemplate,
    userTemplates,
    defaultTemplates
  )

  const isCurrentDefault = resolvedTemplate.id
    ? userTemplates.find((t) => t.id === resolvedTemplate.id)?.is_default
    : defaultTemplates.find((t) => t.name === resolvedTemplate.name)?.is_default

  const handleSetAsDefault = () => {
    setDefault({
      body: resolvedTemplate.id
        ? { template_id: resolvedTemplate.id }
        : { template_name: resolvedTemplate.name },
    })
  }

  return (
    <div>
      {showMeetingDate && <MeetingTimeField />}
      <div className="govuk-form-group flex items-center gap-2">
        <div>
          <label className="govuk-label" htmlFor="template">
            Choose a template:
          </label>
        </div>
        <select
          className="govuk-select govuk-select--subtle"
          id="template"
          value={selectedOptionValue}
          onChange={(e) => handleTemplateChange(e.target.value)}
        >
          {userTemplates.map((template) => (
            <option
              key={getOptionValue(template, true)}
              value={getOptionValue(template, true)}
            >
              {template.name}
              {template.is_default ? ' (Default)' : ''}
            </option>
          ))}
          {defaultTemplates.map((template) => (
            <option
              key={getOptionValue(template, false)}
              value={getOptionValue(template, false)}
            >
              {template.name}
              {template.is_default ? ' (Default)' : ''}
            </option>
          ))}
        </select>
      </div>
      {showWelshLanguageOption ? (
        <fieldset className="govuk-fieldset govuk-!-margin-bottom-2 flex items-center gap-2">
          <div>
            <legend className="govuk-fieldset__legend govuk-!-margin-bottom-0">
              Choose language:
            </legend>
          </div>
          <div
            className="govuk-radios govuk-radios--small govuk-radios--inline"
            data-module="govuk-radios"
          >
            <div className="govuk-radios__item">
              <input
                className="govuk-radios__input"
                id="cymraeg"
                name="language"
                type="radio"
                value="cymraeg"
                defaultChecked
              />
              <label
                className="govuk-label govuk-radios__label"
                htmlFor="cymraeg"
              >
                Cymraeg
              </label>
            </div>
            <div className="govuk-radios__item">
              <input
                className="govuk-radios__input"
                id="english"
                name="language"
                type="radio"
                value="english"
              />
              <label
                className="govuk-label govuk-radios__label"
                htmlFor="english"
              >
                English
              </label>
            </div>
          </div>
        </fieldset>
      ) : (
        <></>
      )}

      {!isLoadingAuthz && (orgs?.length ?? 0) > 0 && (
        <div className="govuk-form-group flex items-center gap-2">
          <div>
            <label className="govuk-label" htmlFor="save-destination">
              Save to:
            </label>
          </div>
          <OrgSelect
            id="save-destination"
            value={selectedOrgId}
            onChange={(orgId) =>
              form.setValue('orgId', orgId === '' ? undefined : orgId)
            }
            requirePermission={'file.create' as Permission}
            personalLabel="Personal space"
          />
        </div>
      )}

      {resolvedTemplate.agenda_usage != 'not_used' && (
        <div className="govuk-form-group">
          <label className="govuk-label" htmlFor="agenda">
            Agenda (
            {resolvedTemplate.agenda_usage == 'optional'
              ? 'optional'
              : 'required'}
            )
          </label>
          <div id="agenda-hint" className="govuk-hint">
            Add discussion points from the meeting that should be included in
            the summary.
          </div>
          <textarea
            className="govuk-textarea govuk-textarea--subtle"
            id="agenda"
            rows={4}
            aria-describedby="agenda-hint"
            {...form.register('agenda', {
              required: resolvedTemplate.agenda_usage == 'required',
            })}
          />
        </div>
      )}
      {!isCurrentDefault && (
        <button
          type="button"
          className="govuk-link govuk-!-margin-bottom-6 float-right text-(--govuk-link-colour)"
          disabled={isSettingDefault}
          onClick={handleSetAsDefault}
        >
          Set <strong>{resolvedTemplate.name}</strong> as default template
        </button>
      )}
    </div>
  )
}
