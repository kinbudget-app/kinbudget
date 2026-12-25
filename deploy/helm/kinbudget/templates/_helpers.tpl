{{- /* Settings shared by every pod of the chart. */ -}}
{{- define "kinbudget.pod" -}}
enableServiceLinks: false # a Service named kinbudget would otherwise inject KINBUDGET_* variables
automountServiceAccountToken: false
{{- with .Values.nodeSelector }}
nodeSelector:
  {{- toYaml . | nindent 2 }}
{{- end }}
{{- end }}
