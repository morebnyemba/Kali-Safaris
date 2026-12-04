# whatsappcrm_backend/flows/definitions/view_available_tours_flow.py
#
# Step 1 of the WhatsApp booking, mirroring the website's "Choose Your Cruise"
# page: every cruise in one list with today's price and duration, one tap to
# start booking it. Details (date, people, departure time) come next in
# booking_flow, as on the website.

VIEW_AVAILABLE_TOURS_FLOW = {
    "name": "view_available_tours_flow",
    "friendly_name": "Choose a Cruise",
    "description": "Lists every bookable cruise with its price; picking one starts the booking.",
    "trigger_keywords": ["view tours", "show tours", "safaris"],
    "is_active": True,
    "steps": [
        {
            "name": "load_tours",
            "is_entry_point": True,
            "type": "action",
            "config": {"actions_to_run": [{"action_type": "load_tour_options", "params_template": {"page": "{{ tour_page|default(0) }}"}}]},
            "transitions": [
                {"to_step": "choose_tour", "priority": 1, "condition_config": {"type": "variable_equals", "variable_name": "tours_available", "value": "True"}},
                {"to_step": "no_tours_available", "priority": 2, "condition_config": {"type": "always_true"}}
            ]
        },
        {
            "name": "choose_tour",
            "type": "question",
            "config": {
                "message_config": {
                    "message_type": "interactive",
                    "interactive": {
                        "type": "list",
                        "header": {"type": "text", "text": "Choose your cruise"},
                        "body": {"text": "Which cruise would you like to book? 🛥️\n\nPrices are per person today. Next you'll pick your date, how many people are coming and your departure time; any seasonal price for your date is shown before you pay."},
                        "footer": {"text": "Step 1 of 3 · Choose cruise"},
                        "action": {
                            "button": "See cruises",
                            "sections": [
                                {"title": "Cruises", "rows": "{{ tour_rows | tojson }}"},
                                {"title": "More options", "rows": "{{ tour_extra_rows | tojson }}"}
                            ]
                        }
                    }
                },
                "reply_config": {"expected_type": "interactive_id", "save_to_variable": "tour_choice"},
                "fallback_config": {"re_prompt_message_text": "Please tap *See cruises* and pick one. Type *menu* for other options."}
            },
            "transitions": [
                {"to_step": "next_tour_page", "priority": 0, "condition_config": {"type": "interactive_reply_id_equals", "value": "more_tours"}},
                {"to_step": "switch_to_custom_tour", "priority": 1, "condition_config": {"type": "interactive_reply_id_equals", "value": "custom_tour"}},
                {"to_step": "switch_to_main_menu", "priority": 2, "condition_config": {"type": "interactive_reply_id_equals", "value": "back_to_menu"}},
                {"to_step": "process_tour_choice", "priority": 3, "condition_config": {"type": "always_true"}}
            ]
        },
        {
            # Long catalogues are shown a page at a time (a WhatsApp list holds 10 rows).
            "name": "next_tour_page",
            "type": "action",
            "config": {"actions_to_run": [{"action_type": "set_context_variable", "variable_name": "tour_page", "value_template": "{{ (tour_page|int) + 1 }}"}]},
            "transitions": [{"to_step": "load_tours", "condition_config": {"type": "always_true"}}]
        },
        {
            "name": "process_tour_choice",
            "type": "action",
            "config": {
                "actions_to_run": [{
                    "action_type": "select_tour_option",
                    "params_template": {"reply_id": "{{ tour_choice }}"}
                }]
            },
            "transitions": [
                {"to_step": "start_booking", "priority": 1, "condition_config": {"type": "variable_equals", "variable_name": "tour_valid", "value": "True"}},
                # The tour was switched off while they were choosing: show the current list again.
                {"to_step": "load_tours", "priority": 2, "condition_config": {"type": "always_true"}}
            ]
        },
        {
            "name": "start_booking",
            "type": "switch_flow",
            "config": {
                "target_flow_name": "booking_flow",
                "initial_context_template": {
                    "tour_id": "{{ tour_id }}",
                    "tour_name": "{{ tour_name }}",
                    "tour_base_price": "{{ tour_base_price }}",
                    "tour_duration_value": "{{ tour_duration_value }}",
                    "tour_duration_unit": "{{ tour_duration_unit }}",
                    "tour_duration_display": "{{ tour_duration_display }}",
                    "tour_price_from": "{{ tour_price_from }}",
                    "tour_description": "{{ tour_description }}"
                }
            },
            "transitions": []
        },
        {
            "name": "switch_to_custom_tour",
            "type": "switch_flow",
            "config": {"target_flow_name": "custom_tour_confirmation_flow", "initial_context_template": {"source_flow": "view_available_tours_flow"}},
            "transitions": []
        },
        {
            "name": "switch_to_main_menu",
            "type": "switch_flow",
            "config": {"target_flow_name": "main_menu"},
            "transitions": []
        },
        {
            "name": "no_tours_available",
            "type": "send_message",
            "config": {
                "message_type": "text",
                "text": {"body": "We're updating our cruises right now. Please check back soon, or type *menu* to talk to an agent or ask for a custom tour."}
            },
            "transitions": [{"to_step": "end_view_tours", "condition_config": {"type": "always_true"}}]
        },
        {
            "name": "end_view_tours",
            "type": "end_flow"
        }
    ]
}
