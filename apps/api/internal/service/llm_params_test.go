package service

import "testing"

func TestCompletionParamsFitTheModel(t *testing.T) {
	for name, reasoning := range map[string]bool{
		"gpt-4o-mini": false, "gpt-4.1": false, "gpt-5-mini": true, "gpt-5.2": true, "openai/gpt-5": true,
		"o3-mini": true, "google/gemini-2.0-flash-001": false, "qwen3.6": false, "gpt-oss": false,
	} {
		params := (&LLMService{model: name}).completionParams(nil, 100, 0.4)
		_, hasTemperature := params["temperature"]
		_, hasOldLimit := params["max_tokens"]
		_, hasNewLimit := params["max_completion_tokens"]
		if hasTemperature == reasoning || hasOldLimit == reasoning || hasNewLimit != reasoning {
			t.Errorf("%s: wrong parameters %v", name, params)
		}
		if _, sent := params["reasoning_effort"]; sent {
			t.Errorf("%s: reasoning_effort must be sent only when configured", name)
		}
	}
}
